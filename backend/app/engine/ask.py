from pydantic import BaseModel

from app.engine.models import Call, Status, parse_json
from app.media import media_received
from app.nebius import NebiusClient

# The same limit for every call of every method.
MAX_TOKENS = 16_384

_BROKEN = {"truncated", "empty", "bad_response"}
_STOPS: dict[str, Status] = {
    "timeout": "timeout",
    "rejected_input": "unsupported_input",
    "too_large": "unsupported_input",
    "over_budget": "over_budget",
}


class EngineStop(Exception):
    """The method cannot go on. The status says why."""

    def __init__(self, status: Status) -> None:
        super().__init__(status)
        self.status = status


def ask[M: BaseModel](
    client: NebiusClient, purpose: str, content: list[dict], shape: type[M], calls: list[Call]
) -> M:
    """Ask once, and once more only if the answer has the wrong format."""
    has_media = any(part["type"] != "text" for part in content)
    for _ in range(2):
        result = client.chat(purpose, content, MAX_TOKENS)
        calls.append(
            Call(
                purpose=purpose,
                status=result.status,
                error=result.error,
                ledger_id=result.call_id,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cost_usd=result.cost_usd,
                latency_ms=result.latency_ms,
                raw=result.raw,
            )
        )
        if result.status != "ok" and result.status not in _BROKEN:
            raise EngineStop(_STOPS.get(result.status, "call_failed"))
        if has_media and media_received(result, content) is False:
            raise EngineStop("unsupported_input")
        answer = parse_json(result.text, shape) if result.status == "ok" else None
        if answer is not None:
            return answer
        calls[-1].status = "format_error"
    raise EngineStop("format_error")
