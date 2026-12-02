"""Runtime query embedding for hybrid search (D13).

Mirrors StandardGraph's prefix-free /api/embed call so query vectors share the
chunk-vector space. A short timeout keeps the tool responsive; any failure
(Ollama down/busy) returns None so search_content degrades to FTS5 keyword
search rather than erroring.
"""

import time

import httpx
import numpy as np

from oer_shared import config

RETRY_AFTER_S = 60.0
_down_until = 0.0  # monotonic time before which we don't retry a failed embedder


def embed_query(text: str) -> np.ndarray:
    """Raises when Ollama is unreachable; after a failure, raises at once for
    RETRY_AFTER_S so a missing Ollama costs one timeout, not one per search."""
    global _down_until
    if time.monotonic() < _down_until:
        raise RuntimeError("embedder unavailable, retrying later")
    try:
        resp = httpx.post(
            f"{config.OLLAMA_BASE_URL}/api/embed",
            json={"model": config.EMBED_MODEL, "input": [text]},
            timeout=config.OLLAMA_QUERY_TIMEOUT_S,
        )
        resp.raise_for_status()
    except httpx.HTTPError:
        _down_until = time.monotonic() + RETRY_AFTER_S
        raise
    return np.array(resp.json()["embeddings"][0], dtype=np.float32)
