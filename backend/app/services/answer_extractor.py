import logging
import uuid
from pydantic import BaseModel, Field

from app.schemas.assessment import Answer, AnswerStatus, Question, Region
from app.services.documents import PageAsset
from app.services.gemini import GeminiService
from app.utils.coordinates import gemini_box_to_region
from app.utils.normalization import normalize_question_number

logger = logging.getLogger(__name__)


class GeminiPageSegment(BaseModel):
    raw_label: str | None = Field(
        default=None,
        description="Explicit question/answer label written by the student (e.g. '1.', 'Ans 1', 'Q2(a)', '2.', 'Ans 3', 'Q4') or null if unlabelled/continuation from previous page",
    )
    normalized_label: str | None = Field(
        default=None,
        description="Normalized question number (e.g. '1', '1(a)', '2', '3') or null if unlabelled",
    )
    text: str = Field(
        description="The exact transcribed handwritten/typed answer content for this segment on this page (including equations, formulas, calculations, code, and text)",
    )
    box_2d: list[int] = Field(
        description="Tight bounding box [ymin, xmin, ymax, xmax] on a 0-1000 scale enclosing ONLY the written ink, diagrams, and labels for this segment on this page",
    )
    is_continuation_from_previous_page: bool = Field(
        default=False,
        description="True if this segment at the top of the page is a continuation of the answer started on the previous page",
    )
    continues_to_next_page: bool = Field(
        default=False,
        description="True if this answer is unfinished at the bottom of the page and continues onto the next page",
    )
    confidence: float = Field(
        default=0.95,
        ge=0.0,
        le=1.0,
        description="Confidence score between 0.0 and 1.0",
    )


class GeminiPageAnalysisResult(BaseModel):
    segments: list[GeminiPageSegment] = Field(
        default_factory=list,
        description="List of distinct handwritten answer segments present on this page",
    )


PAGE_SEGMENTATION_PROMPT = """Analyze this single student answer sheet page carefully.
Your task is to detect each distinct handwritten/typed answer block on this page and extract precise bounding boxes.

CRITICAL RULES TO PREVENT ERRORS AND HALLUCINATIONS:
1. STRICT GROUNDING: ONLY extract answers that are actually written on this page. If a student skipped a question or left space blank, DO NOT invent or assume any answer.
2. PRECISE BOUNDING BOXES:
   - For every answer segment, provide [ymin, xmin, ymax, xmax] in 0-1000 normalized coordinates (0=top/left, 1000=bottom/right).
   - The bounding box must TIGHTLY enclose all handwriting, margin labels, equations, formulas, tables, and student drawings belonging to that answer.
   - Do NOT output full-page boxes (like [0, 0, 1000, 1000]) unless the student literally filled the entire page with a single answer.
   - Do NOT overlap boxes of two different questions.
3. MARGIN & HEADER LABELS:
   - Look closely in the left margin and headers for student labels like "Q1", "Ans 1", "1(a)", "2.", "Ans 3", "Q.4".
   - Extract the label into `raw_label` and normalize it into `normalized_label`.
   - If the student wrote an answer without any number or if it is continuing from the previous page, set `raw_label` and `normalized_label` to null.
4. MULTI-PAGE CONTINUATIONS:
   - If the top section of this page is continuing an answer from the previous page, set `is_continuation_from_previous_page: true`.
   - If the bottom answer on this page is cut off or continues onto the next page, set `continues_to_next_page: true`.

Return the results in the requested JSON schema."""


def stitch_page_segments(
    page_results: list[tuple[PageAsset, list[GeminiPageSegment]]]
) -> list[Answer]:
    """Stitch per-page segments across sequential pages into coherent, multi-page Answer objects."""
    answers: list[Answer] = []
    current_answer: Answer | None = None

    for asset, segments in page_results:
        logger.info("Stitching page %d: %d segment(s)", asset.page, len(segments))
        for segment in segments:
            try:
                region = gemini_box_to_region(segment.box_2d, asset.page, asset.width, asset.height)
            except Exception as box_err:
                logger.warning(
                    "Page %d: Invalid segment bounding box %s (%s). Clamping or fallback.",
                    asset.page,
                    segment.box_2d,
                    box_err,
                )
                try:
                    clamped_box = [
                        max(0, min(1000, segment.box_2d[0])),
                        max(0, min(1000, segment.box_2d[1])),
                        max(0, min(1000, segment.box_2d[2])),
                        max(0, min(1000, segment.box_2d[3])),
                    ]
                    region = gemini_box_to_region(clamped_box, asset.page, asset.width, asset.height)
                except Exception:
                    continue

            raw_label = segment.raw_label.strip() if segment.raw_label else None
            normalized = segment.normalized_label.strip() if segment.normalized_label else (
                normalize_question_number(raw_label) if raw_label else None
            )

            # Determine whether this segment continues the current active answer
            is_continuation = False
            if current_answer is not None:
                if segment.is_continuation_from_previous_page:
                    is_continuation = True
                elif not raw_label and not normalized:
                    # Unlabelled segment at top of page or following previous continuation
                    is_continuation = True
                elif normalized and current_answer.normalizedLabel == normalized:
                    # Student explicitly re-wrote the same question number on continuation page
                    is_continuation = True

            if is_continuation and current_answer is not None:
                # Append region and text to current answer
                current_answer.regions.append(region)
                if asset.page not in current_answer.pages:
                    current_answer.pages.append(asset.page)
                current_answer.text = f"{current_answer.text}\n{segment.text.strip()}".strip()
                current_answer.confidence = min(current_answer.confidence, float(segment.confidence))
                logger.info(
                    "Stitched continuation for answer '%s' onto page %d (pages now: %s)",
                    current_answer.rawLabel or current_answer.normalizedLabel,
                    asset.page,
                    current_answer.pages,
                )
                if not segment.continues_to_next_page:
                    current_answer = None
            else:
                # Start a new distinct Answer
                actual_pages = [asset.page]
                evidence_text = (
                    f"Identified answer with label '{raw_label}' on page {asset.page}"
                    if raw_label
                    else f"Identified unlabelled answer segment on page {asset.page}"
                )
                new_answer = Answer(
                    id=f"a_{uuid.uuid4().hex[:12]}",
                    rawLabel=raw_label,
                    normalizedLabel=normalized,
                    text=segment.text.strip(),
                    regions=[region],
                    pages=actual_pages,
                    confidence=max(0.0, min(1.0, float(segment.confidence))),
                    status=AnswerStatus.UNMATCHED,
                    evidence=[evidence_text],
                )
                answers.append(new_answer)
                if segment.continues_to_next_page:
                    current_answer = new_answer
                else:
                    current_answer = None

    logger.info("Stitching complete: %d unified answer(s) produced across all pages", len(answers))
    return answers


def extract_answers_with_gemini(
    assets: list[PageAsset],
    gemini: GeminiService,
    questions: list[Question] | None = None,
) -> list[Answer]:
    """Extract student answers and multi-page layout bounding boxes using high-resolution per-page Gemini vision."""
    if not assets:
        return []

    logger.info("Starting per-page Gemini answer extraction for %d page(s)", len(assets))
    page_results: list[tuple[PageAsset, list[GeminiPageSegment]]] = []

    for asset in sorted(assets, key=lambda a: a.page):
        logger.info("Analyzing answer sheet page %d (%s)...", asset.page, asset.path.name)
        try:
            result = gemini.analyze(
                prompt=PAGE_SEGMENTATION_PROMPT,
                image_paths=[asset.path],
                schema=GeminiPageAnalysisResult,
                system_instruction=(
                    "You are an expert handwritten exam grader and visual grounding AI. "
                    "Extract accurate bounding boxes for each handwritten answer. "
                    "Never invent answers that are not present on the page."
                ),
            )
            logger.info("Page %d: Gemini found %d segment(s)", asset.page, len(result.segments))
            page_results.append((asset, result.segments))
        except Exception as exc:
            logger.error("Failed to extract segments from page %d (%s): %s", asset.page, asset.path.name, exc, exc_info=True)
            raise

    # Stitch segments across all pages into clean multi-page answers
    unified_answers = stitch_page_segments(page_results)
    return unified_answers
