from pathlib import Path

from app.schemas.assessment import AnswerStatus
from app.services.answer_extractor import (
    GeminiAnswerItem,
    GeminiAnswerRegionItem,
    GeminiAnswerSheetDocumentResult,
    extract_answers_with_gemini,
    merge_multi_page_continuations,
)
from app.services.documents import PageAsset
from app.services.question_extractor import (
    GeminiQuestionItem,
    GeminiQuestionPaperPageResult,
    extract_questions_with_gemini,
)
from app.utils.coordinates import gemini_box_to_bbox, gemini_box_to_region


class DummyGeminiService:
    def __init__(self, question_items=None, answer_items=None):
        self.question_items = question_items or []
        self.answer_items = answer_items or []

    def analyze(self, prompt, image_paths, schema, system_instruction=None):
        if schema == GeminiQuestionPaperPageResult:
            return GeminiQuestionPaperPageResult(questions=self.question_items)
        if schema == GeminiAnswerSheetDocumentResult:
            return GeminiAnswerSheetDocumentResult(answers=self.answer_items)
        raise ValueError(f"Unexpected schema: {schema}")


def test_gemini_coordinate_conversion():
    # Box [ymin, xmin, ymax, xmax] in 0-1000 scale
    box = [100, 200, 500, 800]
    bbox = gemini_box_to_bbox(box, page_width=1000, page_height=2000)
    assert bbox.x == 200.0
    assert bbox.y == 200.0  # 100/1000 * 2000
    assert bbox.width == 600.0  # (800-200)/1000 * 1000
    assert bbox.height == 800.0  # (500-100)/1000 * 2000

    region = gemini_box_to_region(box, page=1, page_width=1000, page_height=2000)
    assert region.page == 1
    assert region.pageWidth == 1000
    assert region.pageHeight == 2000
    assert region.bbox.x == 200.0
    assert region.bbox.y == 200.0


def test_extract_questions_with_gemini(tmp_path):
    fake_img = tmp_path / "page-1.png"
    fake_img.write_bytes(b"dummy")
    asset = PageAsset(page=1, path=fake_img, width=800, height=1200)

    gemini = DummyGeminiService(
        question_items=[
            GeminiQuestionItem(
                display_number="1(a)",
                text="What is machine learning?",
                marks=3.0,
                box_2d=[50, 40, 150, 960],
                confidence=0.99,
            ),
            GeminiQuestionItem(
                display_number="Question 2",
                text="Explain gradient descent.",
                marks=5.0,
                box_2d=[200, 40, 400, 960],
                confidence=0.95,
            ),
        ]
    )

    questions = extract_questions_with_gemini([asset], gemini)
    assert len(questions) == 2
    assert questions[0].displayNumber == "1(a)"
    assert questions[0].normalizedNumber == "1(a)"
    assert questions[0].marks == 3.0
    assert questions[0].page == 1
    assert questions[0].bbox is not None
    assert questions[0].bbox.y == 60.0  # 50/1000 * 1200

    assert questions[1].displayNumber == "Question 2"
    assert questions[1].normalizedNumber == "2"
    assert questions[1].marks == 5.0


def test_extract_multipage_answers_with_gemini(tmp_path):
    img1 = tmp_path / "page-1.png"
    img2 = tmp_path / "page-2.png"
    img3 = tmp_path / "page-3.png"
    for p in (img1, img2, img3):
        p.write_bytes(b"dummy")

    assets = [
        PageAsset(page=1, path=img1, width=1000, height=1500),
        PageAsset(page=2, path=img2, width=1000, height=1500),
        PageAsset(page=3, path=img3, width=1000, height=1500),
    ]

    gemini = DummyGeminiService(
        answer_items=[
            GeminiAnswerItem(
                raw_label="Ans 1",
                normalized_label="1",
                text="Answer 1 part A on page 1, continuing on page 2, and concluding on page 3.",
                regions=[
                    GeminiAnswerRegionItem(page=1, box_2d=[100, 50, 950, 950]),
                    GeminiAnswerRegionItem(page=2, box_2d=[50, 50, 950, 950], is_continuation=True),
                    GeminiAnswerRegionItem(page=3, box_2d=[50, 50, 400, 950], is_continuation=True),
                ],
                pages=[1, 2, 3],
                confidence=0.98,
            ),
            GeminiAnswerItem(
                raw_label="Ans 2",
                normalized_label="2",
                text="Answer 2 begins on page 3 below Answer 1.",
                regions=[
                    GeminiAnswerRegionItem(page=3, box_2d=[450, 50, 900, 950]),
                ],
                pages=[3],
                confidence=0.95,
            ),
        ]
    )

    answers = extract_answers_with_gemini(assets, gemini)
    assert len(answers) == 2

    # Verify Answer 1 spans all 3 pages with 3 separate layout bounding boxes
    ans1 = answers[0]
    assert ans1.normalizedLabel == "1"
    assert ans1.pages == [1, 2, 3]
    assert len(ans1.regions) == 3
    assert ans1.regions[0].page == 1
    assert ans1.regions[1].page == 2
    assert ans1.regions[2].page == 3
    assert ans1.regions[0].bbox.height > 0
    assert ans1.regions[1].bbox.height > 0
    assert ans1.regions[2].bbox.height > 0

    # Verify Answer 2 is correctly on page 3
    ans2 = answers[1]
    assert ans2.normalizedLabel == "2"
    assert ans2.pages == [3]
    assert len(ans2.regions) == 1
    assert ans2.regions[0].page == 3
