import json
from pathlib import Path
from typing import Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

CaseId = Literal["paper_fold", "part_orientation", "ingredient_order"]
CASE_IDS: tuple[CaseId, ...] = get_args(CaseId)


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: CaseId
    video: str = Field(min_length=1)
    manual: str = Field(min_length=1)
    expected_action: str = Field(min_length=1)
    expected_start_s: float = Field(ge=0, allow_inf_nan=False)
    expected_end_s: float = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def interval_is_ordered(self) -> Self:
        if self.expected_end_s <= self.expected_start_s:
            raise ValueError("expected_end_s must be after expected_start_s")
        return self


def load_cases(path: Path) -> list[tuple[Case, Path]]:
    """Read the case file. Video paths start at the folder that holds it."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    cases = TypeAdapter(list[Case]).validate_python(data)
    if sorted(c.id for c in cases) != sorted(CASE_IDS):
        raise ValueError(f"the case file needs exactly one of each: {', '.join(CASE_IDS)}")
    return [(c, path.parent / c.video) for c in sorted(cases, key=lambda c: CASE_IDS.index(c.id))]
