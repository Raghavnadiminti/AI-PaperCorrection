import logging
import uuid
from pydantic import BaseModel, Field

from app.schemas.assessment import Question
from app.services.documents import PageAsset
from app.services.gemini import GeminiService
from app.utils.coordinates import gemini_box_to_bbox
from app.utils.normalization import normalize_question_number, parent_number

logger = logging.getLogger(__name__)


class GeminiQuestionItem(BaseModel):
    display_number: str = Field(description="The question label as printed, e.g. '1', '1(a)', 'Q2', 'Question 3'")
    text: str = Field(description="The complete question text, including options, subparts, or statements")
    marks: float | None = Field(default=None, description="Marks or points allocated for this question if printed, e.g. 5.0")
    box_2d: list[int] = Field(
        default_factory=lambda: [0, 0, 1000, 1000],
        description="Bounding box [ymin, xmin, ymax, xmax] of the question on the page in 0-1000 normalized scale",
    )
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score between 0.0 and 1.0")


class GeminiQuestionPaperPageResult(BaseModel):
    questions: list[GeminiQuestionItem] = Field(default_factory=list, description="List of questions found on this page")


QUESTION_EXTRACTION_PROMPT = """Analyze this question paper page.
Extract all distinct printed questions and subquestions.

For each question:
1. Identify the question label/number exactly as printed (e.g. '1.', '1(a)', 'Q2', '3(i)').
2. Transcribe the full question text, including any context, formulas, options, or subparts.
3. Extract the marks/points allocated if explicitly printed on the paper (e.g., '[5 marks]' -> 5.0), or null if not specified.
4. Provide the exact visual bounding box [ymin, xmin, ymax, xmax] enclosing the question on the page, normalized to a 0-1000 scale (0 is top/left, 1000 is bottom/right).
5. Assign a confidence score (0.0 to 1.0).

Return the results in the requested JSON schema."""


def extract_questions_with_gemini(assets: list[PageAsset], gemini: GeminiService) -> list[Question]:
    """Extract printed questions from question paper page images using Gemini vision."""
    questions: list[Question] = []
    logger.info("Starting Gemini question extraction for %d page(s)", len(assets))
    for asset in assets:
        try:
            result = gemini.analyze(
                prompt=QUESTION_EXTRACTION_PROMPT,
                image_paths=[asset.path],
                schema=GeminiQuestionPaperPageResult,
                system_instruction="You are an expert exam paper analyzer. Extract questions, labels, marks, and layout bounding boxes accurately in JSON format.",
            )
            logger.info("Page %d: Gemini extracted %d question item(s)", asset.page, len(result.questions))
            for item in result.questions:
                raw_label = item.display_number.strip()
                normalized = normalize_question_number(raw_label) or raw_label
                try:
                    bbox = gemini_box_to_bbox(item.box_2d, asset.width, asset.height)
                except Exception as box_err:
                    logger.warning("Page %d: Invalid question bounding box %s: %s", asset.page, item.box_2d, box_err)
                    bbox = None

                q = Question(
                    id=f"q_{uuid.uuid4().hex[:12]}",
                    displayNumber=raw_label,
                    normalizedNumber=normalized,
                    text=item.text.strip(),
                    page=asset.page,
                    bbox=bbox,
                    pageWidth=asset.width,
                    pageHeight=asset.height,
                    order=len(questions),
                    parentId=parent_number(normalized),
                    marks=item.marks,
                    confidence=max(0.0, min(1.0, float(item.confidence))),
                )
                questions.append(q)
        except Exception as exc:
            logger.error("Failed to extract questions from page %d (%s): %s", asset.page, asset.path.name, exc, exc_info=True)
            raise

    logger.info("Completed question extraction: %d total question(s) found", len(questions))
    return questions
