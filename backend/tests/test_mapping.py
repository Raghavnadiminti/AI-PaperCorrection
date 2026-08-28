from app.schemas.assessment import Answer, BoundingBox, Question, Region
from app.services.mapping import map_answers


def question(identifier, number, order=0, text="Explain photosynthesis light energy chlorophyll"):
    return Question(id=identifier, displayNumber=number, normalizedNumber=number, text=text, page=1, order=order)


def answer(identifier, label=None, text="", regions=None):
    regions = regions or [Region(page=1, bbox=BoundingBox(x=10, y=10, width=100, height=50), pageWidth=1000, pageHeight=1000)]
    return Answer(id=identifier, rawLabel=label, normalizedLabel=label, text=text, regions=regions, pages=[1], confidence=0.9)


def test_out_of_order_explicit_mapping_and_unanswered():
    mappings = map_answers(
        [question("q1", "1", 0), question("q2", "2", 1)],
        [answer("a2", "2"), answer("a1", "1")],
    )
    assert [mapping.answerId for mapping in mappings] == ["a1", "a2"]
    assert all(mapping.status == "ANSWERED" for mapping in mappings)


def test_unanswered_and_unmatched_are_not_fabricated():
    answers = [answer("extra", "99", "unrelated")]
    mapping = map_answers([question("q1", "1")], answers)[0]
    assert mapping.status == "UNANSWERED"
    assert mapping.answerId is None and not mapping.regions
    assert answers[0].status == "UNMATCHED"


def test_duplicate_labels_are_ambiguous():
    mapping = map_answers([question("q1", "1")], [answer("a1", "1"), answer("a2", "1")])[0]
    assert mapping.status == "AMBIGUOUS"
    assert mapping.method == "AMBIGUOUS"


def test_high_confidence_unlabelled_semantic_match():
    q = question("q1", "1", text="light energy chlorophyll photosynthesis glucose oxygen")
    a = answer("a1", text="photosynthesis uses light energy and chlorophyll to make glucose and oxygen")
    mapping = map_answers([q], [a])[0]
    assert mapping.status == "ANSWERED"
    assert mapping.method == "SEMANTIC_MATCH"
