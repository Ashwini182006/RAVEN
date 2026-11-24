from __future__ import annotations

import asyncio
import json
import logging
import math
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import Settings

logger = logging.getLogger(__name__)


class EmbeddingProviderError(Exception):
    pass


class EmbeddingNotConfigured(Exception):
    pass


class OpenAIEmbeddingProvider:
    def __init__(self, settings: Settings):
        self.provider_name = settings.embedding_provider
        self.api_key = settings.embedding_api_key
        self.model = settings.embedding_model
        self.url = settings.embedding_api_url
        self.timeout = settings.embedding_timeout_seconds
        self.configured = bool(self.api_key and self.model)

    async def embed_texts(self, texts: list[str], *, task: str | None = None) -> list[list[float]]:
        if not self.configured:
            raise EmbeddingNotConfigured("Semantic search is not configured. Set RAVEN_EMBEDDING_API_KEY for the configured embeddings provider.")
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("Embedding input cannot be empty")
        request_body: dict[str, Any] = {"model": self.model, "input": texts}
        if self.provider_name == "jina":
            request_body.update({"task": task or "retrieval.passage", "normalized": True, "embedding_type": "float"})
        else:
            request_body["encoding_format"] = "float"
        payload = json.dumps(request_body).encode("utf-8")
        request = Request(self.url, data=payload, headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}, method="POST")
        try:
            body = await asyncio.to_thread(self._send, request)
        except Exception as exc:
            logger.warning("RAVEN embedding provider request failed (%s)", type(exc).__name__)
            raise EmbeddingProviderError("The embedding provider could not complete the request. Retry or check server configuration.") from exc
        try:
            response = json.loads(body)
            items = response["data"]
            vectors = [None] * len(texts)
            for item in items:
                index = item["index"]
                vector = item["embedding"]
                if not isinstance(index, int) or not 0 <= index < len(texts) or vectors[index] is not None:
                    raise ValueError("invalid embedding index")
                if not isinstance(vector, list) or not vector:
                    raise ValueError("empty embedding")
                parsed = [float(value) for value in vector]
                if any(not math.isfinite(value) for value in parsed):
                    raise ValueError("invalid embedding values")
                vectors[index] = parsed
            if any(vector is None for vector in vectors):
                raise ValueError("embedding response is incomplete")
            dimensions = {len(vector) for vector in vectors}
            if len(dimensions) != 1:
                raise ValueError("inconsistent embedding dimensions")
            return vectors  # type: ignore[return-value]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning("RAVEN embedding provider returned malformed output")
            raise EmbeddingProviderError("The embedding provider returned an invalid response. Retry the search.") from exc

    def _send(self, request: Request) -> bytes:
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return response.read(8_000_001)
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise RuntimeError("embedding transport error") from exc
