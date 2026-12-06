import json
import logging
import re
from typing import Any
import httpx
from fastapi import HTTPException, status

from app.config import get_settings


logger = logging.getLogger(__name__)

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
FALLBACK_GENERATION_MODELS = ["gemini-3-flash-preview", "gemini-3.1-flash-lite"]
_URL_KEY_RE = re.compile(r"([?&]key=)[^&\s'\"]+", re.IGNORECASE)


def _require_gemini_key() -> str:
    settings = get_settings()
    if not settings.gemini_api_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY is not configured on the backend server.",
        )
    return settings.gemini_api_key.strip()


def _gemini_headers(api_key: str) -> dict[str, str]:
    """Pass Gemini API key via HTTP header rather than URL query parameters."""
    return {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }


def _sanitize_error_message(exc: Exception, api_key: str) -> str:
    """Redact any API key or sensitive query string from exception messages."""
    msg = str(exc)
    if api_key:
        msg = msg.replace(api_key, "[REDACTED]")
    msg = _URL_KEY_RE.sub(r"\1[REDACTED]", msg)
    return msg[:300]


def embed_text(text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]:
    """Generate a single embedding vector using the configured Gemini embedding model."""
    settings = get_settings()
    api_key = _require_gemini_key()
    url = f"{GEMINI_BASE_URL}/models/{settings.gemini_embedding_model}:embedContent"
    payload = {
        "content": {"parts": [{"text": text}]},
        "taskType": task_type,
        "outputDimensionality": settings.embedding_dimensions,
    }
    try:
        response = httpx.post(url, headers=_gemini_headers(api_key), json=payload, timeout=30.0)
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        logger.warning("Gemini embedding request timed out.")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Gemini embedding service timed out. Please retry.",
        ) from exc
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        logger.warning("Gemini embedding returned HTTP %s.", code)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gemini embedding service returned HTTP {code}.",
        ) from exc
    except httpx.HTTPError as exc:
        safe_msg = _sanitize_error_message(exc, api_key)
        logger.warning("Gemini embedding network error: %s", safe_msg)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach Gemini embedding service.",
        ) from exc

    values = response.json().get("embedding", {}).get("values")
    if not values:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini embedding response did not contain vector values.",
        )
    return [float(v) for v in values]


def embed_texts(texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
    """Generate embedding vectors for multiple text chunks via Gemini batchEmbedContents."""
    if not texts:
        return []

    settings = get_settings()
    api_key = _require_gemini_key()
    url = f"{GEMINI_BASE_URL}/models/{settings.gemini_embedding_model}:batchEmbedContents"
    model_path = f"models/{settings.gemini_embedding_model}"

    vectors: list[list[float]] = []
    # Batch in groups of 50 to stay within Gemini API limits.
    for start in range(0, len(texts), 50):
        batch = texts[start : start + 50]
        payload = {
            "requests": [
                {
                    "model": model_path,
                    "content": {"parts": [{"text": chunk}]},
                    "taskType": task_type,
                    "outputDimensionality": settings.embedding_dimensions,
                }
                for chunk in batch
            ]
        }
        try:
            response = httpx.post(
                url, headers=_gemini_headers(api_key), json=payload, timeout=45.0
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            logger.warning("Gemini batch embedding timed out.")
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Gemini batch embedding service timed out. Please retry.",
            ) from exc
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            logger.warning("Gemini batch embedding returned HTTP %s.", code)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Gemini batch embedding service returned HTTP {code}.",
            ) from exc
        except httpx.HTTPError as exc:
            safe_msg = _sanitize_error_message(exc, api_key)
            logger.warning("Gemini batch embedding network error: %s", safe_msg)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unable to reach Gemini batch embedding service.",
            ) from exc

        embeddings = response.json().get("embeddings", [])
        if len(embeddings) != len(batch):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Mismatch between submitted chunks and returned embeddings.",
            )
        for item in embeddings:
            vectors.append([float(v) for v in item.get("values", [])])

    return vectors


def generate_content(
    system_prompt: str,
    user_prompt: str,
    response_mime_type: str | None = None,
    temperature: float = 0.2,
) -> str:
    """Call Gemini generateContent (with fallback models on 404/429/503) and return text."""
    settings = get_settings()
    api_key = _require_gemini_key()

    generation_config: dict[str, Any] = {"temperature": temperature}
    if response_mime_type:
        generation_config["responseMimeType"] = response_mime_type

    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": generation_config,
    }

    candidates_order = [settings.gemini_model] + [
        m for m in FALLBACK_GENERATION_MODELS if m != settings.gemini_model
    ]

    last_status_code: int | None = None
    last_error_reason = "Gemini generation failed."
    response: httpx.Response | None = None
    for model_name in candidates_order:
        url = f"{GEMINI_BASE_URL}/models/{model_name}:generateContent"
        try:
            resp = httpx.post(url, headers=_gemini_headers(api_key), json=payload, timeout=60.0)
            if resp.status_code in (404, 429, 503):
                last_status_code = resp.status_code
                last_error_reason = f"Model {model_name} unavailable (HTTP {resp.status_code})."
                logger.warning("Gemini fallback triggered: %s", last_error_reason)
                continue
            resp.raise_for_status()
            response = resp
            break
        except httpx.TimeoutException:
            last_status_code = 504
            last_error_reason = f"Model {model_name} timed out."
            logger.warning("Gemini generation timeout on model %s.", model_name)
            continue
        except httpx.HTTPStatusError as exc:
            last_status_code = exc.response.status_code
            last_error_reason = f"Gemini service returned HTTP {last_status_code}."
            logger.warning("Gemini HTTP error on %s: HTTP %s", model_name, last_status_code)
            continue
        except httpx.HTTPError as exc:
            safe_msg = _sanitize_error_message(exc, api_key)
            last_error_reason = "Unable to reach Gemini generation service."
            logger.warning("Gemini network error on %s: %s", model_name, safe_msg)
            continue

    if response is None:
        http_status = (
            status.HTTP_504_GATEWAY_TIMEOUT
            if last_status_code == 504
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(status_code=http_status, detail=last_error_reason)

    candidates = response.json().get("candidates", [])
    if not candidates:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini returned no completion candidates.",
        )

    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(part.get("text", "") for part in parts).strip()
    if not text:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini returned an empty response.",
        )
    return text


def generate_json(system_prompt: str, user_prompt: str, temperature: float = 0.1) -> Any:
    """Call Gemini with JSON response mode and parse the resulting JSON payload."""
    raw = generate_content(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        response_mime_type="application/json",
        temperature=temperature,
    )
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:].strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Gemini returned malformed JSON output.",
        ) from exc
