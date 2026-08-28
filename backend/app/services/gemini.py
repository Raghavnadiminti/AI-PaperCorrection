import logging
import time
from enum import StrEnum
from pathlib import Path
from typing import TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.services.gemini_key_pool import GeminiKeyPool

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class GeminiErrorCategory(StrEnum):
    RETRYABLE_TRANSIENT = "RETRYABLE_TRANSIENT"
    CREDENTIAL_FAILURE = "CREDENTIAL_FAILURE"
    NON_RETRYABLE_REQUEST_ERROR = "NON_RETRYABLE_REQUEST_ERROR"


class GeminiServiceError(RuntimeError):
    def __init__(self, category: GeminiErrorCategory, message: str):
        super().__init__(message)
        self.category = category


def classify_error(exc: Exception) -> GeminiErrorCategory:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    text = str(exc).lower()
    if status in {401, 403} or any(term in text for term in ("api key not valid", "unauthenticated", "permission denied")):
        return GeminiErrorCategory.CREDENTIAL_FAILURE
    if status in {408, 429, 500, 502, 503, 504} or any(term in text for term in ("timeout", "temporarily unavailable", "resource exhausted")):
        return GeminiErrorCategory.RETRYABLE_TRANSIENT
    return GeminiErrorCategory.NON_RETRYABLE_REQUEST_ERROR


class GeminiService:
    def __init__(self, pool: GeminiKeyPool, model: str, max_attempts: int = 3, timeout_seconds: int = 90):
        self.pool, self.model = pool, model
        self.max_attempts, self.timeout_seconds = max_attempts, timeout_seconds

    def analyze(self, prompt: str, image_paths: list[Path], schema: type[T], system_instruction: str | None = None) -> T:
        if not len(self.pool):
            err_msg = "No Gemini API keys are configured. Please set GEMINI_API_KEY in backend/.env"
            logger.error("gemini_no_keys_configured: %s", err_msg)
            raise GeminiServiceError(GeminiErrorCategory.CREDENTIAL_FAILURE, err_msg)
        excluded: set[int] = set()
        last_error: GeminiServiceError | None = None
        for attempt in range(1, self.max_attempts + 1):
            key = self.pool.acquire(excluded)
            if key is None:
                logger.warning("gemini_all_keys_unavailable: No available keys in pool (attempt %d/%d)", attempt, self.max_attempts)
                break
            excluded.add(key.index)
            started = time.monotonic()
            try:
                client = genai.Client(api_key=key.secret, http_options=types.HttpOptions(timeout=self.timeout_seconds * 1000))
                parts = [prompt]
                for path in image_paths:
                    parts.append(types.Part.from_bytes(data=path.read_bytes(), mime_type="image/png"))
                config_args = {
                    "response_mime_type": "application/json",
                    "response_json_schema": schema.model_json_schema(),
                    "temperature": 0.0,
                }
                if system_instruction:
                    config_args["system_instruction"] = system_instruction
                response = client.models.generate_content(
                    model=self.model,
                    contents=parts,
                    config=types.GenerateContentConfig(**config_args),
                )
                raw_text = (response.text or "").strip()
                if raw_text.startswith("```json"):
                    raw_text = raw_text[7:]
                elif raw_text.startswith("```"):
                    raw_text = raw_text[3:]
                if raw_text.endswith("```"):
                    raw_text = raw_text[:-3]
                raw_text = raw_text.strip()
                try:
                    parsed = schema.model_validate_json(raw_text)
                except Exception as parse_err:
                    logger.error(
                        "gemini_schema_validation_error: Failed to validate Gemini response against schema %s. Raw response: %s. Error: %s",
                        schema.__name__,
                        raw_text,
                        parse_err,
                        exc_info=True,
                    )
                    raise parse_err
                self.pool.report_success(key.index)
                logger.info(
                    "gemini_success: Call to %s succeeded on attempt %d with key #%d (duration: %.2fs)",
                    self.model,
                    attempt,
                    key.index,
                    time.monotonic() - started,
                )
                return parsed
            except Exception as exc:
                duration = time.monotonic() - started
                category = classify_error(exc)
                err_detail = f"Gemini API call failed on attempt {attempt}/{self.max_attempts} with key #{key.index} ({category}): {type(exc).__name__}: {exc}"
                last_error = GeminiServiceError(category, err_detail)
                self.pool.report_failure(key.index, credential=category == GeminiErrorCategory.CREDENTIAL_FAILURE)
                logger.warning("gemini_failure: %s (duration: %.2fs)", err_detail, duration, exc_info=True)
                if category == GeminiErrorCategory.NON_RETRYABLE_REQUEST_ERROR:
                    raise last_error from exc
                if attempt < self.max_attempts:
                    delay = min(2 ** (attempt - 1), 4)
                    logger.info("Retrying Gemini request after %.1fs delay (attempt %d/%d)...", delay, attempt + 1, self.max_attempts)
                    time.sleep(delay)
        cooldown_err = f"All available Gemini keys are cooling down or exhausted. Last error: {last_error}"
        logger.error("gemini_exhausted: %s", cooldown_err)
        raise last_error or GeminiServiceError(GeminiErrorCategory.RETRYABLE_TRANSIENT, cooldown_err)

