from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, ValidationError

Method = Literal["text_only", "S", "D"]
Level = Literal["high", "medium", "low"]
Status = Literal[
    "ok",
    "no_candidate",
    "not_visible",
    "timeout",
    "unsupported_input",
    "format_error",
    "over_budget",
    "call_failed",
]


def parse_json[M: BaseModel](text: str, shape: type[M]) -> M | None:
    """Find the JSON object in an answer. None means the format was wrong."""
    try:
        return shape.model_validate_json(text[text.find("{") : text.rfind("}") + 1])
    except ValidationError:
        return None


def _one_question(value: str) -> str:
    value = value.strip()
    marks = value.count("?") + value.count("？")
    if marks != 1 or value[-1] not in "?？" or "\n" in value:
        raise ValueError("must be one question")
    return value


# --- What the model returns. Times are seconds, as shown in the prompts. ---


class SeenAction(BaseModel):
    start_s: float = Field(allow_inf_nan=False)
    end_s: float = Field(allow_inf_nan=False)
    object: str
    action: str
    before: str = ""
    after: str = ""
    visibility: Literal["visible", "partly_visible", "not_visible"]


class SeenActions(BaseModel):
    observations: list[SeenAction]


class Draft(BaseModel):
    """A possible gap, before the shared rules are applied."""

    step_id: str
    # Position in the observation list, from 0. The text-only method has none.
    observation: int | None = None
    object: str = Field(min_length=1)
    action: str = Field(min_length=1)
    relation: Literal["missing", "conflict", "already_written", "order_only", "hand_adjustment"]
    impact: Level
    certainty: Level
    question: Annotated[str, Field(max_length=200), AfterValidator(_one_question)]
    # A sentence the author can start from. It is never used without approval.
    instruction: str = Field(default="", max_length=300)


class Drafts(BaseModel):
    candidates: list[Draft]


class SeenAndDrafts(BaseModel):
    observations: list[SeenAction]
    candidates: list[Draft]


# --- What the engine returns. Every method uses the same form. ---


class Step(BaseModel):
    step_id: str
    text: str


class Observation(BaseModel):
    observation_id: str
    start_ms: int
    end_ms: int
    object: str
    action: str
    before: str
    after: str
    visibility: Literal["visible", "partly_visible"]


class Candidate(BaseModel):
    candidate_id: str
    observation_id: str | None
    step_id: str
    kind: Literal["missing", "conflict"]
    object: str
    action: str
    question: str
    instruction: str = ""
    certainty: Level
    rank: int


class Dropped(BaseModel):
    action: str
    reason: str


class Call(BaseModel):
    purpose: str
    status: str
    error: str | None
    ledger_id: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    cost_usd: float | None
    latency_ms: int | None
    raw: str


class EngineResult(BaseModel):
    method: Method
    status: Status
    mock: bool
    model: str
    observations: list[Observation] = []
    candidates: list[Candidate] = []
    dropped: list[Dropped] = []
    calls: list[Call] = []

    @property
    def cost_usd(self) -> float | None:
        """None when any call has an unknown cost."""
        costs = [c.cost_usd for c in self.calls]
        return sum(costs) if costs and None not in costs else None
