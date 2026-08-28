import logging
import shutil
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

from app.config import Settings
from app.schemas.assessment import (
    ApiError, Assessment, AssessmentSummary, JobResponse, JobStage, ProcessingState,
)
from app.services.answer_extractor import extract_answers_with_gemini
from app.services.documents import render_document
from app.services.gemini import GeminiService, GeminiServiceError
from app.services.gemini_key_pool import GeminiKeyPool
from app.services.mapping import MappingConfig, map_answers
from app.services.question_extractor import extract_questions_with_gemini
from app.utils.files import ValidatedUpload

logger = logging.getLogger(__name__)


@dataclass
class Job:
    id: str
    root: Path
    processing: ProcessingState
    created_at: float = field(default_factory=time.monotonic)
    result: Assessment | None = None
    error: ApiError | None = None


class JobStore:
    def __init__(self, settings: Settings, gemini: GeminiService | None = None):
        self.settings = settings
        self.gemini = gemini or GeminiService(
            pool=GeminiKeyPool(cooldown_seconds=settings.gemini_key_cooldown_seconds),
            model=settings.gemini_model,
            max_attempts=settings.gemini_max_attempts,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
        self._jobs: dict[str, Job] = {}
        self._lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="assessment")

    def create(self, question_upload: ValidatedUpload, answer_upload: ValidatedUpload) -> Job:
        self.cleanup_expired()
        identifier = uuid.uuid4().hex
        root = Path(tempfile.mkdtemp(prefix=f"assessment-{identifier[:8]}-"))
        job = Job(identifier, root, ProcessingState(stage=JobStage.VALIDATING, progress=5, message="Files validated"))
        with self._lock:
            self._jobs[identifier] = job
        self._executor.submit(self._process_safely, job, question_upload, answer_upload)
        return job

    def get(self, identifier: str) -> Job | None:
        with self._lock:
            return self._jobs.get(identifier)

    def response(self, job: Job) -> JobResponse:
        return JobResponse(id=job.id, processing=job.processing, error=job.error)

    def update(self, job: Job, stage: JobStage, progress: int, message: str):
        job.processing = ProcessingState(stage=stage, progress=progress, message=message, degradedReasons=job.processing.degradedReasons)

    def _process_safely(self, job: Job, question_upload: ValidatedUpload, answer_upload: ValidatedUpload):
        try:
            self._process(job, question_upload, answer_upload)
        except Exception as exc:
            logger.exception("Assessment processing fatal failure for job %s at stage %s: %s", job.id, job.processing.stage, exc)
            job.error = ApiError(code="PROCESSING_FAILED", message=f"Assessment processing failed at stage '{job.processing.stage}': {exc}", stage=job.processing.stage)
            job.processing = ProcessingState(stage=JobStage.ERROR, message=f"Processing failed: {exc}")
            shutil.rmtree(job.root, ignore_errors=True)

    def _process(self, job: Job, question_upload: ValidatedUpload, answer_upload: ValidatedUpload):
        logger.info("Job %s: Starting assessment processing for question_paper='%s', answer_sheet='%s'", job.id, question_upload.filename, answer_upload.filename)
        self.update(job, JobStage.READING_QUESTION_PAPER, 10, "Rendering question paper")
        question_doc, question_assets = render_document(question_upload, job.root / "questions", f"/api/assessments/{job.id}/pages/questions")
        logger.info("Job %s: Rendered %d question page(s)", job.id, len(question_assets))

        self.update(job, JobStage.READING_ANSWER_SHEET, 20, "Rendering answer sheet")
        answer_doc, answer_assets = render_document(answer_upload, job.root / "answers", f"/api/assessments/{job.id}/pages/answers")
        logger.info("Job %s: Rendered %d answer page(s)", job.id, len(answer_assets))

        self.update(job, JobStage.EXTRACTING_QUESTIONS, 30, "Extracting printed questions via Gemini")
        degraded: list[str] = []
        try:
            questions = extract_questions_with_gemini(question_assets, self.gemini)
            logger.info("Job %s: Extracted %d question(s)", job.id, len(questions))

            self.update(job, JobStage.EXTRACTING_ANSWERS, 55, "Extracting answers & layout boxes via Gemini")
            answers = extract_answers_with_gemini(answer_assets, self.gemini, questions=questions)
            logger.info("Job %s: Extracted %d answer(s)", job.id, len(answers))
        except GeminiServiceError as exc:
            logger.error("Job %s: Gemini extraction failed (degraded state): %s", job.id, exc, exc_info=True)
            questions, answers = [], []
            degraded.append(f"AI_SERVICE_UNAVAILABLE: {exc}")
        except Exception as exc:
            logger.error("Job %s: Unexpected error during AI extraction: %s", job.id, exc, exc_info=True)
            questions, answers = [], []
            degraded.append(f"AI_EXTRACTION_ERROR: {exc}")

        self.update(job, JobStage.MAPPING_ANSWERS, 75, "Mapping answers to questions")
        mappings = map_answers(questions, answers, MappingConfig(semantic_threshold=self.settings.ambiguous_threshold))

        self.update(job, JobStage.VALIDATING_RESULTS, 90, "Validating coordinates and result")
        unmatched = [answer for answer in answers if answer.status == "UNMATCHED"]
        summary = AssessmentSummary(
            totalQuestions=len(questions),
            answered=sum(m.status == "ANSWERED" for m in mappings),
            unanswered=sum(m.status == "UNANSWERED" for m in mappings),
            ambiguous=sum(m.status == "AMBIGUOUS" for m in mappings),
            unmatchedAnswers=len(unmatched),
        )
        final_stage = JobStage.DEGRADED if degraded else JobStage.COMPLETED
        msg = "Assessment ready" if not degraded else f"Assessment ready with limited extraction ({'; '.join(degraded)})"
        processing = ProcessingState(stage=final_stage, progress=100, message=msg, degradedReasons=degraded)
        job.result = Assessment(
            id=job.id, questionPaper=question_doc, answerSheet=answer_doc, questions=questions,
            answers=answers, mappings=mappings, unmatchedAnswers=unmatched, processing=processing, summary=summary,
        )
        job.processing = processing
        logger.info(
            "Job %s completed: stage=%s, totalQuestions=%d, answered=%d, unanswered=%d, ambiguous=%d, unmatchedAnswers=%d",
            job.id,
            final_stage,
            summary.totalQuestions,
            summary.answered,
            summary.unanswered,
            summary.ambiguous,
            summary.unmatchedAnswers,
        )

    def page_path(self, job: Job, document: str, page: int) -> Path | None:
        folder = "questions" if document == "questions" else "answers" if document == "answers" else None
        if not folder or page < 1:
            return None
        path = job.root / folder / f"page-{page}.png"
        return path if path.is_file() else None

    def cleanup_expired(self):
        cutoff = time.monotonic() - self.settings.job_ttl_seconds
        with self._lock:
            expired = [identifier for identifier, job in self._jobs.items() if job.created_at < cutoff]
            jobs = [self._jobs.pop(identifier) for identifier in expired]
        for job in jobs:
            shutil.rmtree(job.root, ignore_errors=True)

    def close(self):
        self._executor.shutdown(wait=True, cancel_futures=True)
        with self._lock:
            jobs, self._jobs = list(self._jobs.values()), {}
        for job in jobs:
            shutil.rmtree(job.root, ignore_errors=True)
