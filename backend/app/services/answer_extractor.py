import logging
import uuid
from pydantic import BaseModel, Field

from app.schemas.assessment import Answer, AnswerStatus, Question, Region
from app.services.documents import PageAsset
from app.services.gemini import GeminiService
from app.utils.coordinates import gemini_box_to_region
from app.utils.normalization import normalize_question_number

logger = logging.getLogger(__name__)


class GeminiAnswerRegionItem(BaseModel):
    page: int = Field(
        description="The 1-indexed page number where this answer portion is located (e.g. 1, 2, 3)",
    )
    box_2d: list[int] = Field(
        default_factory=lambda: [0, 0, 1000, 1000],
        description="Bounding box [ymin, xmin, ymax, xmax] on a 0-1000 scale enclosing this portion of the answer on this specific page",
    )
    is_continuation: bool = Field(
        default=False,
        description="True if this region on this page is a continuation of the answer started on an earlier page",
    )


class GeminiAnswerItem(BaseModel):
    raw_label: str | None = Field(
        default=None,
        description="The written question/answer label if present (e.g. '1.', 'Ans 1', 'Q2(a)', '2.', 'Ans 3') or null if unlabelled/continuation",
    )
    normalized_label: str | None = Field(
        default=None,
        description="Normalized question number corresponding to the question paper (e.g. '1', '1(a)', '2', '3')",
    )
    text: str = Field(
        description="The complete transcribed student answer text across all pages it spans (including all handwriting, calculations, equations, steps, bullet points, and code)",
    )
    regions: list[GeminiAnswerRegionItem] = Field(
        default_factory=list,
        description="Layout bounding boxes for every page this answer appears on. CRITICAL: If an answer spans multiple pages (e.g. Page 1, Page 2, Page 3), include a region entry for EACH page with its corresponding bounding box!",
    )
    pages: list[int] = Field(
        default_factory=list,
        description="List of all 1-indexed page numbers where this answer is located (e.g. [1, 2] or [1, 2, 3])",
    )
    confidence: float = Field(default=0.95, ge=0.0, le=1.0, description="Confidence score between 0.0 and 1.0")


class GeminiAnswerSheetDocumentResult(BaseModel):
    answers: list[GeminiAnswerItem] = Field(
        default_factory=list,
        description="List of all student answers across the document, correctly unified across multiple pages",
    )


def build_answer_prompt(num_pages: int, questions: list[Question] | None = None) -> str:
    question_context = ""
    if questions:
        q_lines = [f"- Question {q.displayNumber}: {q.text[:150]}" for q in questions]
        question_context = "\n\nEXAM QUESTION PAPER REFERENCE:\n" + "\n".join(q_lines)

    return f"""You are analyzing a student answer sheet containing {num_pages} page(s) in sequential order (Page 1 to Page {num_pages}).{question_context}

YOUR TASK:
Identify every distinct answer written by the student across all pages, transcribe the full written content, and provide exact layout bounding boxes.

CRITICAL MULTI-PAGE INSTRUCTIONS:
- Students frequently write long answers that span across 2, 3, or more pages (e.g. starting on Page 1, continuing on Page 2, and finishing on Page 3).
- DO NOT split a continuing answer into separate disjoint answers.
- When an answer continues from Page 1 onto Page 2, group it under the SAME answer entry.
- In `regions`, provide a separate bounding box `box_2d` for EACH page where the answer appears (e.g., one region with page=1, and another region with page=2).
- In `pages`, list all pages where the answer appears (e.g., [1, 2]).
- Transcribe the complete answer content combining all pages into `text`.

BOUNDING BOX ACCURACY REQUIREMENTS:
- Coordinates [ymin, xmin, ymax, xmax] must use 0 to 1000 normalized integers (0=top/left, 1000=bottom/right of that page).
- Top edge (ymin): The topmost pixel of written text or question label for this answer on this page.
- Left edge (xmin): The leftmost stroke of writing, including margin numbers (e.g. 'Ans 1' in margin).
- Bottom edge (ymax): The bottommost stroke of writing/drawing for this answer on this page.
- Right edge (xmax): The rightmost stroke of writing/drawing for this answer on this page.
- Tight bounding: The box MUST enclose all handwriting, diagrams, equations, and drawings belonging to this answer on that page, without overlapping into the next question's answer.
- Continuation pages: For a continuation on Page 2, ymin is near the top of the written text on Page 2, and ymax is where that answer ends (before the next answer begins).

Return the unified results in the requested JSON schema."""


def merge_multi_page_continuations(answers: list[Answer]) -> list[Answer]:
    """Merge answers that have the same normalized label or unlabelled continuation blocks across pages."""
    if not answers:
        return []

    merged: list[Answer] = []
    by_label: dict[str, Answer] = {}

    for ans in answers:
        label = ans.normalizedLabel
        if label and label in by_label:
            # Merge with existing answer with same label
            existing = by_label[label]
            existing.text = f"{existing.text}\n{ans.text}".strip()
            existing.regions.extend(ans.regions)
            existing.pages = sorted(list(set(existing.pages + ans.pages)))
            existing.confidence = min(existing.confidence, ans.confidence)
            existing.evidence.extend(ans.evidence)
            logger.info("Merged multi-page answer continuation for label '%s' across pages %s", label, existing.pages)
        else:
            # Check if this is an unlabelled answer that continues the immediately preceding answer
            if not label and merged and ans.pages and merged[-1].pages and ans.pages[0] == merged[-1].pages[-1] + 1:
                prev = merged[-1]
                prev.text = f"{prev.text}\n{ans.text}".strip()
                prev.regions.extend(ans.regions)
                prev.pages = sorted(list(set(prev.pages + ans.pages)))
                prev.confidence = min(prev.confidence, ans.confidence)
                prev.evidence.append(f"Linked unlabelled continuation from page {ans.pages[0]}")
                logger.info("Attached unlabelled continuation on page %d to preceding answer '%s'", ans.pages[0], prev.rawLabel or prev.normalizedLabel)
            else:
                merged.append(ans)
                if label:
                    by_label[label] = ans

    return merged


def extract_answers_with_gemini(
    assets: list[PageAsset],
    gemini: GeminiService,
    questions: list[Question] | None = None,
    batch_size: int = 8,
) -> list[Answer]:
    """Extract student answers and multi-page layout bounding boxes using Gemini vision."""
    if not assets:
        return []

    raw_answers: list[Answer] = []
    assets_by_page = {a.page: a for a in assets}
    logger.info("Starting multi-page Gemini answer extraction for %d page(s)", len(assets))

    # Process pages in batches of up to `batch_size` pages (with 1 page overlap if chunked)
    chunks: list[list[PageAsset]] = []
    if len(assets) <= batch_size:
        chunks = [assets]
    else:
        step = max(1, batch_size - 1)
        for i in range(0, len(assets), step):
            chunk = assets[i : i + batch_size]
            if chunk:
                chunks.append(chunk)
            if i + batch_size >= len(assets):
                break

    for chunk_idx, chunk_assets in enumerate(chunks):
        chunk_pages = [a.page for a in chunk_assets]
        logger.info("Processing answer sheet chunk %d/%d (pages %s)", chunk_idx + 1, len(chunks), chunk_pages)
        prompt = build_answer_prompt(len(chunk_assets), questions)

        try:
            result = gemini.analyze(
                prompt=prompt,
                image_paths=[a.path for a in chunk_assets],
                schema=GeminiAnswerSheetDocumentResult,
                system_instruction="You are an expert exam evaluation AI. Accurately detect student answers across single and multi-page spans with precise bounding boxes in JSON format.",
            )
            logger.info("Chunk %d: Gemini extracted %d answer item(s)", chunk_idx + 1, len(result.answers))

            for item in result.answers:
                raw_label = item.raw_label.strip() if item.raw_label else None
                normalized = item.normalized_label.strip() if item.normalized_label else normalize_question_number(raw_label)
                if normalized:
                    normalized = normalize_question_number(normalized) or normalized

                regions_list: list[Region] = []
                # Map each region in item.regions
                for r_item in item.regions:
                    # Account for chunk page numbering or absolute page numbering
                    page_num = r_item.page
                    if page_num not in assets_by_page:
                        # Check if 1-indexed relative to chunk
                        if 1 <= page_num <= len(chunk_assets):
                            page_num = chunk_assets[page_num - 1].page

                    asset = assets_by_page.get(page_num)
                    if not asset:
                        logger.warning("Invalid page %d in answer region, skipping region", r_item.page)
                        continue

                    try:
                        reg = gemini_box_to_region(r_item.box_2d, page_num, asset.width, asset.height)
                        regions_list.append(reg)
                    except Exception as box_err:
                        logger.warning("Invalid box %s on page %d: %s", r_item.box_2d, page_num, box_err)

                # Fallback if regions list was empty but pages was provided
                if not regions_list and item.pages:
                    for p in item.pages:
                        page_num = p if p in assets_by_page else (chunk_assets[p - 1].page if 1 <= p <= len(chunk_assets) else None)
                        asset = assets_by_page.get(page_num)
                        if asset:
                            try:
                                reg = gemini_box_to_region([50, 50, 950, 950], asset.page, asset.width, asset.height)
                                regions_list.append(reg)
                            except Exception:
                                pass

                if not regions_list:
                    continue

                actual_pages = sorted(list(set(r.page for r in regions_list)))
                evidence_text = f"Gemini identified answer for label '{raw_label or normalized}' across page(s) {actual_pages}"
                ans = Answer(
                    id=f"a_{uuid.uuid4().hex[:12]}",
                    rawLabel=raw_label,
                    normalizedLabel=normalized,
                    text=item.text.strip(),
                    regions=regions_list,
                    pages=actual_pages,
                    confidence=max(0.0, min(1.0, float(item.confidence))),
                    status=AnswerStatus.UNMATCHED,
                    evidence=[evidence_text],
                )
                raw_answers.append(ans)
        except Exception as exc:
            logger.error("Failed to extract answers from chunk (pages %s): %s", chunk_pages, exc, exc_info=True)
            raise

    # Merge multi-page continuations and deduplicate
    unified_answers = merge_multi_page_continuations(raw_answers)
    logger.info("Completed answer extraction: %d unified answer(s) across all pages", len(unified_answers))
    return unified_answers
