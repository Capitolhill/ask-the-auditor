"""The one place that talks HTTP to the local Ollama server.

Everything that can go wrong with a model server is handled here, once:
timeouts, retries with exponential backoff, "too busy" (429) and server errors,
and a clear message when the server is not running at all.
"""

import os
import time

import httpx

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class ModelUnavailable(RuntimeError):
    """The model server could not be reached or kept failing. Shown to the user as-is."""


def post(path: str, body: dict, timeout: float = 300, max_attempts: int = 4) -> dict:
    """POST to Ollama, retrying transient failures with backoff of 1s, 2s, 4s..."""
    last_error = ""
    for attempt in range(max_attempts):
        try:
            response = httpx.post(f"{OLLAMA_URL}{path}", json=body, timeout=timeout)
            if response.status_code not in RETRYABLE_STATUS:
                response.raise_for_status()
                return response.json()
            last_error = f"HTTP {response.status_code}: {response.text[:200]}"
            # Honour the server's own wait time when it gives one.
            wait = float(response.headers.get("retry-after", 2 ** attempt))
        except httpx.ConnectError:
            raise ModelUnavailable(
                f"Cannot reach the model server at {OLLAMA_URL}. Start it with `ollama serve`."
            )
        except httpx.TimeoutException:
            last_error = f"timed out after {timeout}s"
            wait = 2 ** attempt
        if attempt < max_attempts - 1:
            time.sleep(wait)
    raise ModelUnavailable(f"Model server kept failing after {max_attempts} attempts ({last_error}).")
