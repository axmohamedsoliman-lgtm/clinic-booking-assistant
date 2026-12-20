import json
import math
from typing import Any

import httpx
from fastapi import HTTPException

from app.config import AI_API_KEY, AI_BASE_URL, AI_EMBEDDING_MODEL, AI_MODEL


def _post(endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not AI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="AI is not configured. Add your provider key to AI_API_KEY in .env, then restart the app.",
        )
    try:
        response = httpx.post(
            f"{AI_BASE_URL}{endpoint}",
            headers={"Authorization": f"Bearer {AI_API_KEY}"},
            json=payload,
            timeout=45,
        )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach the AI provider: {exc}") from exc
    if response.is_error:
        detail = response.text[:500] or response.reason_phrase
        raise HTTPException(status_code=502, detail=f"AI provider returned HTTP {response.status_code}: {detail}")
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="AI provider returned an invalid JSON response.") from exc


def complete_json(messages: list[dict[str, str]]) -> dict[str, Any]:
    result = _post(
        "/chat/completions",
        {
            "model": AI_MODEL,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": messages,
        },
    )
    try:
        content = result["choices"][0]["message"]["content"]
        decoded = json.loads(content)
        if not isinstance(decoded, dict):
            raise ValueError("Expected a JSON object")
        return decoded
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="AI response did not match the required JSON format.") from exc


def embed_texts(texts: list[str]) -> list[list[float]] | None:
    if not AI_EMBEDDING_MODEL or not AI_API_KEY or not texts:
        return None
    result = _post("/embeddings", {"model": AI_EMBEDDING_MODEL, "input": texts})
    try:
        items = sorted(result["data"], key=lambda item: item["index"])
        vectors = [item["embedding"] for item in items]
        if len(vectors) != len(texts) or any(not vector for vector in vectors):
            raise ValueError("Embedding response length mismatch")
        return vectors
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="AI provider returned invalid embeddings.") from exc


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        return 0.0
    denominator = math.sqrt(sum(x * x for x in left) * sum(y * y for y in right))
    return sum(x * y for x, y in zip(left, right)) / denominator if denominator else 0.0
