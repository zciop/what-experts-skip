"""Direct calls to Nebius Token Factory."""

import json
import time
from dataclasses import dataclass

import httpx2

from app.config import Settings
from app.ledger import BudgetExceeded, Ledger

# Documented for /v1/chat/completions, for every model. Limits for this model are not documented.
MAX_VIDEO_URL_CHARS = 13_981_514
MAX_BODY_BYTES = 128 * 1024 * 1024


@dataclass(frozen=True)
class CallResult:
    # ok, truncated, empty, timeout, connection_error, unauthorized, rejected_input,
    # rate_limited, http_error, bad_response, too_large or over_budget
    status: str
    text: str = ""
    raw: str = ""
    error: str | None = None
    call_id: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: float | None = None
    latency_ms: int | None = None


def _http_status_name(code: int) -> str:
    if code in (401, 403):
        return "unauthorized"
    if code in (400, 413, 415, 422):
        return "rejected_input"
    return "rate_limited" if code == 429 else "http_error"


def _count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None


def worst_case_usd(settings: Settings, max_tokens: int) -> float:
    """How a video is counted is not documented, so assume a completely full context."""
    return (
        settings.model_context_tokens * settings.price_input_usd_per_million
        + max_tokens * settings.price_output_usd_per_million
    ) / 1_000_000


class NebiusClient:
    def __init__(
        self,
        settings: Settings,
        mock_transport: httpx2.BaseTransport | None = None,
        timeout_s: float = 300,
    ) -> None:
        self.settings = settings
        self.mock = mock_transport is not None
        self.ledger = Ledger(settings.database_file, settings.cost_limit_usd)
        self._key = "mock" if self.mock else settings.nebius_api_key.get_secret_value().strip()
        self._http = httpx2.Client(
            base_url=settings.nebius_base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {self._key}"},
            timeout=timeout_s,
            transport=mock_transport,
        )

    def close(self) -> None:
        self._http.close()

    def _hide_key(self, text: str) -> str:
        return text.replace(self._key, "[hidden]") if self._key and not self.mock else text

    def model_problem(self) -> str | None:
        """Ask for the model list, which is free. Return a problem, or None if all is well."""
        try:
            response = self._http.get("models")
            if response.status_code != 200:
                return f"model list: {_http_status_name(response.status_code)}" + (
                    f" (HTTP {response.status_code})"
                )
            names = [entry["id"] for entry in response.json()["data"]]
        except httpx2.HTTPError as error:
            return f"model list: {type(error).__name__}"
        except (ValueError, KeyError, TypeError):
            return "model list: unexpected answer"
        if self.settings.nebius_model not in names:
            return f"{self.settings.nebius_model} is not in the model list of this account"
        return None

    def chat(self, purpose: str, content: list[dict], max_tokens: int) -> CallResult:
        """Send one user message. Never retries: every attempt is a separate recorded call."""
        s = self.settings
        payload = {
            "model": s.nebius_model,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": max_tokens,
            # Recommended for vision on the NVIDIA model card.
            "temperature": 0.6,
            "top_p": 0.95,
        }
        body = json.dumps(payload).encode()
        if len(body) > MAX_BODY_BYTES:
            return CallResult("too_large", error=f"request is {len(body)} bytes")
        try:
            worst_case = worst_case_usd(s, max_tokens)
            call_id = self.ledger.start(purpose, s.nebius_model, self.mock, worst_case)
        except BudgetExceeded as error:
            return CallResult("over_budget", error=str(error))

        started = time.monotonic()
        result = self._send(body)
        latency_ms = round((time.monotonic() - started) * 1000)
        cost = None
        if result.prompt_tokens is not None and result.completion_tokens is not None:
            cost = (
                result.prompt_tokens * s.price_input_usd_per_million
                + result.completion_tokens * s.price_output_usd_per_million
            ) / 1_000_000
        if self.mock:
            cost = None
        self.ledger.finish(
            call_id,
            result.status,
            latency_ms,
            result.prompt_tokens,
            result.completion_tokens,
            cost,
            result.error,
        )
        return CallResult(
            status=result.status,
            text=result.text,
            raw=result.raw,
            error=result.error,
            call_id=call_id,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            cost_usd=cost,
            latency_ms=latency_ms,
        )

    def _send(self, body: bytes) -> CallResult:
        try:
            response = self._http.post(
                "chat/completions", content=body, headers={"Content-Type": "application/json"}
            )
        except httpx2.TimeoutException as error:
            return CallResult("timeout", error=type(error).__name__)
        except httpx2.HTTPError as error:
            return CallResult("connection_error", error=type(error).__name__)
        raw = self._hide_key(response.text)
        if response.status_code != 200:
            error = f"HTTP {response.status_code}: {raw[:500]}"
            return CallResult(_http_status_name(response.status_code), raw=raw, error=error)
        try:
            data = json.loads(raw)
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
            usage = data.get("usage") or {}
            tokens = _count(usage.get("prompt_tokens")), _count(usage.get("completion_tokens"))
            if not isinstance(text, str):
                raise TypeError("content is not text")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            return CallResult("bad_response", raw=raw, error="unexpected answer format")
        status, error = "ok", None
        if choice.get("finish_reason") == "length":
            status, error = "truncated", "the answer hit the output limit"
        elif not text.strip():
            status, error = "empty", "the answer has no text"
        return CallResult(status, text, raw, error, None, *tokens)
