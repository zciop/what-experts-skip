"""The list of clips, the answers a person confirms, and the rules that keep the sets apart."""

import hashlib
import json
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from app.config import REPO_ROOT
from app.video import MAX_DURATION_S
from evals.pilot.run import save_json

HOME = REPO_ROOT / "data" / "bench"
SetName = Literal["A", "B", "dev"]
Kind = Literal["deleted", "normal", "habit"]
# The pass marks are counts, so the size of a scored set never changes.
REQUIRED = {"deleted": 40, "normal": 20}


class DataError(ValueError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(Strict):
    dataset: str
    url: str
    license: str
    # A person sets these to true after reading the terms.
    external_inference_ok: bool = False
    publish_clips_ok: bool = False
    note: str = ""


class Reserved(Strict):
    dataset: str
    recording_id: str
    kind: Kind


class Item(Strict):
    case_id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    set: SetName
    dataset: str
    recording_id: str
    camera: str
    kind: Kind
    # Position of the clip in the original recording.
    start_s: float = Field(ge=0, allow_inf_nan=False)
    end_s: float = Field(gt=0, allow_inf_nan=False)

    @property
    def length_s(self) -> float:
        return self.end_s - self.start_s

    @model_validator(mode="after")
    def length_is_allowed(self) -> Self:
        if not 0 < self.length_s <= MAX_DURATION_S:
            raise ValueError(f"{self.case_id}: a clip must be 0 to {MAX_DURATION_S} seconds long")
        return self


def _performance(entry: Item | Reserved) -> tuple[str, str]:
    """The camera is left out on purpose: another angle is still the same performance."""
    return entry.dataset.strip().casefold(), entry.recording_id.strip().casefold()


class Manifest(Strict):
    sources: list[Source] = []
    items: list[Item] = []
    reserved_b: list[Reserved] = []
    b_seal: str | None = None

    def _b_hash(self) -> str:
        entries = sorted([*_performance(r), r.kind] for r in self.reserved_b)
        return hashlib.sha256(json.dumps(entries).encode()).hexdigest()

    def seal_b(self) -> None:
        self.b_seal = self._b_hash()

    def check(self) -> None:
        """Raise DataError when a recording is shared between sets or set B was changed."""
        problems = []
        ids = [i.case_id for i in self.items]
        problems += [
            f"case {i} appears twice" for i in sorted({i for i in ids if ids.count(i) > 1})
        ]
        reserved = {_performance(r): r.kind for r in self.reserved_b}
        if len(reserved) != len(self.reserved_b):
            problems.append("set B lists a recording twice")
        if self.reserved_b and self.b_seal != self._b_hash():
            problems.append("set B changed after it was sealed")
        used: dict[tuple[str, str], str] = {}
        known = {s.dataset for s in self.sources}
        for item in self.items:
            key = _performance(item)
            if item.dataset not in known:
                problems.append(f"{item.case_id}: no source entry for {item.dataset}")
            if key in used:
                problems.append(f"{item.case_id} and {used[key]} use the same recording")
            used[key] = item.case_id
            if item.set == "B" and reserved.get(key) != item.kind:
                problems.append(f"{item.case_id}: not in the sealed list of set B")
            if item.set != "B" and key in reserved:
                problems.append(f"{item.case_id}: this recording is reserved for set B")
        if problems:
            raise DataError("; ".join(problems))


class Annotation(Strict):
    """What a person confirms about one clip. Times are seconds from the start of the clip."""

    case_id: str
    steps: list[str]
    deleted: int | None = None
    answer_action: str = ""
    allowed: list[str] = []
    answer_start_s: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    answer_end_s: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    drafted_by: Literal["tool", "person"] = "person"
    confirmed: bool = False

    @field_validator("steps", "allowed")
    @classmethod
    def one_line_each(cls, values: list[str]) -> list[str]:
        return [text for value in values if (text := " ".join(value.split()))]

    def manual(self) -> str:
        """The text a method gets, without the deleted step or any sign of it."""
        return "\n".join(s for i, s in enumerate(self.steps) if i != self.deleted)

    def problems(self, item: Item) -> list[str]:
        found = []
        if len(self.steps) < 2:
            found.append("at least two steps are needed")
        if item.kind != "deleted":
            if self.deleted is not None:
                found.append("only a deletion case can have a deleted step")
            return found
        if self.deleted is None or not 0 <= self.deleted < len(self.steps):
            found.append("choose the step to delete")
        if not self.answer_action.strip():
            found.append("write the expected action")
        start, end = self.answer_start_s, self.answer_end_s
        if start is None or end is None or not start < end <= item.length_s + 0.1:
            found.append("the expected time must be inside the clip")
        return found


class Bench:
    """The files under data/bench. Nothing here is ever committed."""

    def __init__(self, home: Path = HOME) -> None:
        self.home = home

    def manifest(self) -> Manifest:
        path = self.home / "manifest.json"
        if not path.is_file():
            raise DataError(f"no clip list at {path}")
        manifest = Manifest.model_validate_json(path.read_text(encoding="utf-8"))
        manifest.check()
        return manifest

    def annotations(self) -> dict[str, Annotation]:
        path = self.home / "annotations.json"
        if not path.is_file():
            return {}
        rows = TypeAdapter(list[Annotation]).validate_json(path.read_text(encoding="utf-8"))
        return {a.case_id: a for a in rows}

    def save_manifest(self, manifest: Manifest) -> None:
        manifest.check()
        self.home.mkdir(parents=True, exist_ok=True)
        save_json(self.home / "manifest.json", manifest.model_dump())

    def save_annotations(self, annotations: dict[str, Annotation]) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        rows = [annotations[key].model_dump() for key in sorted(annotations)]
        save_json(self.home / "annotations.json", rows)

    def clip(self, item: Item) -> Path:
        return self.home / "clips" / f"{item.case_id}.mp4"

    def ready(self, set_name: SetName) -> tuple[list[tuple[Item, Annotation]], list[str]]:
        """Confirmed cases of a set, and every reason why the set cannot be scored yet."""
        manifest, annotations = self.manifest(), self.annotations()
        allowed = {s.dataset for s in manifest.sources if s.external_inference_ok}
        cases, problems, waiting = [], [], 0
        for item in manifest.items:
            if item.set != set_name:
                continue
            note = annotations.get(item.case_id)
            if note is None or not note.confirmed or note.problems(item):
                waiting += 1
                continue
            if item.dataset not in allowed:
                problems.append(f"{item.dataset}: sending clips to the model is not confirmed")
            if not self.clip(item).is_file():
                problems.append(f"{item.case_id}: the clip has not been cut")
            cases.append((item, note))
        if waiting:
            problems.append(f"{waiting} cases are not confirmed by a person")
        for kind, need in REQUIRED.items():
            have = sum(item.kind == kind for item, _ in cases)
            if have != need:
                problems.append(f"{have} confirmed {kind} cases, exactly {need} needed")
        return cases, sorted(set(problems))
