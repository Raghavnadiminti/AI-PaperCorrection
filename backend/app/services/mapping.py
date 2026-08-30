import logging
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.schemas.assessment import (
    Answer, AnswerStatus, Mapping, MappingMethod, MappingStatus, Question,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MappingConfig:
    semantic_threshold: float = 0.80
    ambiguity_margin: float = 0.15


def _token_similarity(question: str, answer: str) -> float:
    q = " ".join(question.lower().split())
    a = " ".join(answer.lower().split())
    if not q or not a or len(a.split()) < 3:
        return 0.0
    q_tokens = set(q.split())
    a_tokens = set(a.split())
    overlap = len(q_tokens & a_tokens) / max(len(q_tokens), 1)
    sequence = SequenceMatcher(None, q, a).ratio()
    return min(1.0, 0.7 * overlap + 0.3 * sequence)


def map_answers(
    questions: list[Question],
    answers: list[Answer],
    config: MappingConfig | None = None,
) -> list[Mapping]:
    """Map questions to student answers with strict anti-hallucination guarantees."""
    config = config or MappingConfig()
    available = {answer.id: answer for answer in answers}
    result: list[Mapping] = []

    for question in sorted(questions, key=lambda item: item.order):
        # 1. Exact explicit label matching (highest fidelity)
        exact = [a for a in available.values() if a.normalizedLabel and a.normalizedLabel == question.normalizedNumber]
        if len(exact) == 1:
            answer = exact[0]
            answer.status = AnswerStatus.MATCHED
            available.pop(answer.id)
            logger.info("Mapped Question %s -> Answer %s (label '%s', %d region(s))", question.displayNumber, answer.id, answer.rawLabel or answer.normalizedLabel, len(answer.regions))
            result.append(Mapping(
                questionId=question.id,
                answerId=answer.id,
                status=MappingStatus.ANSWERED,
                confidence=max(0.92, answer.confidence),
                method=MappingMethod.EXPLICIT_LABEL,
                evidence=[f"Identified student answer label '{answer.rawLabel or answer.normalizedLabel}' across page(s) {answer.pages}"],
                regions=answer.regions,
            ))
            continue

        if len(exact) > 1:
            logger.warning("Question %s has ambiguous duplicate answer labels", question.displayNumber)
            result.append(Mapping(
                questionId=question.id,
                answerId=None,
                status=MappingStatus.AMBIGUOUS,
                confidence=0.5,
                method=MappingMethod.AMBIGUOUS,
                evidence=["Multiple answers found with the same question label in student submission"],
                regions=[region for answer in exact for region in answer.regions],
            ))
            continue

        # 2. Strict semantic matching for unlabelled handwritten blocks
        unlabeled = [a for a in available.values() if not a.normalizedLabel and len(a.text.split()) >= 3]
        scores = sorted(
            ((_token_similarity(question.text, answer.text), answer) for answer in unlabeled),
            key=lambda pair: pair[0],
            reverse=True,
        )
        best_score = scores[0][0] if scores else 0.0
        margin = best_score - (scores[1][0] if len(scores) > 1 else 0.0)

        if scores and best_score >= config.semantic_threshold and margin >= config.ambiguity_margin:
            answer = scores[0][1]
            answer.status = AnswerStatus.MATCHED
            available.pop(answer.id)
            logger.info("Semantic match for Question %s -> Answer %s (score %.2f)", question.displayNumber, answer.id, best_score)
            result.append(Mapping(
                questionId=question.id,
                answerId=answer.id,
                status=MappingStatus.ANSWERED,
                confidence=best_score,
                method=MappingMethod.SEMANTIC_MATCH,
                evidence=[f"Unlabelled handwritten answer directly matches question content (confidence {int(best_score*100)}%)"],
                regions=answer.regions,
            ))
        elif scores and best_score >= config.semantic_threshold - config.ambiguity_margin and best_score >= 0.70:
            result.append(Mapping(
                questionId=question.id,
                answerId=None,
                status=MappingStatus.AMBIGUOUS,
                confidence=best_score,
                method=MappingMethod.AMBIGUOUS,
                evidence=["Candidate unlabelled answer found but confidence is ambiguous"],
                regions=scores[0][1].regions,
            ))
        else:
            # 3. Explicitly unanswered (NO hallucinated answers or bounding boxes)
            logger.info("Question %s: No answer found (marked UNANSWERED)", question.displayNumber)
            result.append(Mapping(
                questionId=question.id,
                answerId=None,
                status=MappingStatus.UNANSWERED,
                confidence=1.0,
                method=MappingMethod.NONE,
                evidence=["No answer found for this question in the student's submission"],
                regions=[],
            ))

    return result

