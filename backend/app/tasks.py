"""Tasks, the author's answers and the approved changes. Nothing here calls the model.

What the video shows (the result), what the author says (reason, condition) and what happened
when the action was left out (omission_result) are stored apart and never mixed.
"""

import json
import secrets
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.db import connect
from app.engine.manual import split_steps
from app.engine.models import Candidate, EngineResult, Step

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    guide_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    title TEXT NOT NULL,
    success_rule TEXT NOT NULL,
    manual TEXT NOT NULL,
    consent_at TEXT NOT NULL,
    video TEXT,
    duration_s REAL,
    state TEXT NOT NULL,
    error TEXT,
    result TEXT,
    example INTEGER NOT NULL DEFAULT 0,
    answered_at TEXT
);
CREATE TABLE IF NOT EXISTS live_runs (started_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS decisions (
    task_id TEXT NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    candidate_id TEXT NOT NULL,
    class TEXT NOT NULL,
    reason TEXT NOT NULL,
    condition TEXT NOT NULL,
    omission_result TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (task_id, candidate_id)
);
CREATE TABLE IF NOT EXISTS changes (
    task_id TEXT NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    candidate_id TEXT NOT NULL,
    new_text TEXT NOT NULL,
    position TEXT NOT NULL,
    approval TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (task_id, candidate_id)
);
CREATE TABLE IF NOT EXISTS guides (
    task_id TEXT NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (task_id, version)
);
"""

State = Literal["needs_video", "ready", "running", "done", "failed"]
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class TaskError(ValueError):
    """The message is a short code that the screen turns into a sentence."""


class TaskInput(BaseModel):
    title: Annotated[Line, Field(min_length=1, max_length=120)]
    success_rule: Annotated[Line, Field(min_length=1)]
    manual: Annotated[str, Field(max_length=20_000)]
    # The video may be sent to an outside model only after this is ticked.
    consent: Literal[True]

    @model_validator(mode="after")
    def has_steps(self) -> Self:
        if not 1 <= len(split_steps(self.manual)) <= 60:
            raise ValueError("the manual needs 1 to 60 steps")
        return self


class Decision(BaseModel):
    kind: Literal["required", "conditional", "habit", "unsure"]
    reason: Line = ""
    condition: Line = ""
    omission_result: Line = ""


class Change(BaseModel):
    new_text: Line
    position: Literal["before", "after"] = "after"
    approval: Literal["pending", "approved", "rejected"]


class Part(BaseModel):
    """One line of the guide. An original line always keeps the author's words."""

    origin: Literal["original", "added", "replaced"]
    text: str
    reason: str = ""
    condition: str = ""
    omission_result: str = ""
    clip_ms: tuple[int, int] | None = None


class GuideStep(BaseModel):
    step_id: str
    parts: list[Part]


class Guide(BaseModel):
    title: str
    success_rule: str
    mock: bool
    steps: list[GuideStep]


class Example(BaseModel):
    """A finished task that is stored with the program. See app/example.py."""

    title: str
    success_rule: str
    manual: str
    duration_s: float
    answered_at: str
    result: EngineResult


class Item(BaseModel):
    candidate: Candidate
    clip_ms: tuple[int, int] | None
    seen: str | None
    before: str
    after: str
    decision: Decision | None
    change: Change | None


class TaskView(BaseModel):
    id: str
    title: str
    success_rule: str
    steps: list[Step]
    state: State
    error: str | None
    duration_s: float | None
    # ok, no_candidate or not_visible when the state is done.
    outcome: str | None
    mock: bool
    # A copy of the saved example: the model answered earlier, nothing is sent now.
    example: bool
    model: str | None
    answered_at: str | None
    items: list[Item]
    guide_id: str
    guide_version: int | None
    # The published guide differs from the changes that are approved now.
    guide_outdated: bool


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Tasks:
    def __init__(self, database: Path) -> None:
        self.database = database
        with connect(database) as db:
            db.executescript(SCHEMA)
            # Databases from before the saved example do not have these two columns.
            present = {row[1] for row in db.execute("PRAGMA table_info(tasks)")}
            for name, kind in (("example", "INTEGER NOT NULL DEFAULT 0"), ("answered_at", "TEXT")):
                if name not in present:
                    db.execute(f"ALTER TABLE tasks ADD COLUMN {name} {kind}")

    def _row(self, db: sqlite3.Connection, task_id: str) -> sqlite3.Row:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise LookupError(task_id)
        return row

    def create(self, new: TaskInput) -> TaskView:
        task_id, guide_id, now = secrets.token_urlsafe(16), secrets.token_urlsafe(16), _now()
        with connect(self.database) as db:
            db.execute(
                "INSERT INTO tasks (id, guide_id, created_at, title, success_rule, manual,"
                " consent_at, state) VALUES (?, ?, ?, ?, ?, ?, ?, 'needs_video')",
                (task_id, guide_id, now, new.title, new.success_rule, new.manual, now),
            )
        return self.view(task_id)

    def delete(self, task_id: str) -> str | None:
        """Delete the task and everything that belongs to it. Returns its own video name."""
        with connect(self.database) as db:
            row = self._row(db, task_id)
            if row["state"] == "running":
                raise TaskError("running")
            db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            # All copies of the example share one video.
            return None if row["example"] else row["video"]

    def set_video(self, task_id: str, name: str, duration_s: float) -> str | None:
        """Returns the name of the video that was replaced."""
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, task_id)
            self._check_open(row)
            db.execute(
                "UPDATE tasks SET video = ?, duration_s = ?, state = 'ready', error = NULL,"
                " result = NULL WHERE id = ?",
                (name, duration_s, task_id),
            )
            return row["video"]

    @staticmethod
    def _check_open(row: sqlite3.Row) -> None:
        """Questions that were already asked are never thrown away by a second look."""
        if row["state"] == "running":
            raise TaskError("running")
        if row["result"] and json.loads(row["result"])["candidates"]:
            raise TaskError("already_asked")

    def check_open(self, task_id: str) -> None:
        with connect(self.database) as db:
            self._check_open(self._row(db, task_id))

    def copy_example(self, example: "Example", video: str) -> TaskView:
        """Give a visitor an own copy with the saved questions."""
        task_id, now = secrets.token_urlsafe(16), _now()
        with connect(self.database) as db:
            db.execute(
                "INSERT INTO tasks (id, guide_id, created_at, title, success_rule, manual,"
                " consent_at, video, duration_s, state, result, example, answered_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'done', ?, 1, ?)",
                (
                    task_id,
                    secrets.token_urlsafe(16),
                    now,
                    example.title,
                    example.success_rule,
                    example.manual,
                    now,
                    video,
                    example.duration_s,
                    example.result.model_dump_json(),
                    example.answered_at,
                ),
            )
        return self.view(task_id)

    def example_from(self, task_id: str) -> tuple["Example", str]:
        """The saved form of a finished task, without the raw answers of the model."""
        with connect(self.database) as db:
            row = self._row(db, task_id)
        if row["state"] != "done" or row["example"]:
            raise TaskError("not_done")
        result = EngineResult.model_validate_json(row["result"])
        for call in result.calls:
            call.raw, call.error = "", None
        example = Example(
            title=row["title"],
            success_rule=row["success_rule"],
            manual=row["manual"],
            duration_s=row["duration_s"],
            answered_at=row["answered_at"],
            result=result,
        )
        return example, row["video"]

    def delete_old(self, days: int) -> list[str]:
        """Delete example copies after a day and tasks after some days. Returns video names."""
        now = datetime.now(UTC)
        day_ago = (now - timedelta(days=1)).isoformat(timespec="milliseconds")
        limit = (now - timedelta(days=days)).isoformat(timespec="milliseconds") if days else ""
        with connect(self.database) as db:
            where = (
                "state != 'running' AND ((example = 1 AND created_at < ?) OR created_at < ?)"
                " AND id NOT IN (SELECT task_id FROM studies)"
            )
            rows = db.execute(f"SELECT video, example FROM tasks WHERE {where}", (day_ago, limit))
            names = [name for name, example in rows if name and not example]
            db.execute(f"DELETE FROM tasks WHERE {where}", (day_ago, limit))
        return names

    def start(self, task_id: str, live_limit: int | None) -> None:
        """live_limit is None for MOCK runs, which cost nothing and are not counted."""
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, task_id)
            self._check_open(row)
            if row["state"] == "needs_video":
                raise TaskError("needs_video")
            if live_limit is not None:
                now = time.time()
                db.execute("DELETE FROM live_runs WHERE started_at < ?", (now - 86400,))
                if db.execute("SELECT COUNT(*) FROM live_runs").fetchone()[0] >= live_limit:
                    raise TaskError("daily_limit")
                db.execute("INSERT INTO live_runs VALUES (?)", (now,))
            db.execute("UPDATE tasks SET state = 'running', error = NULL WHERE id = ?", (task_id,))

    def finish(self, task_id: str, result: EngineResult | None, error: str | None) -> None:
        saved = result.model_dump_json() if result else None
        with connect(self.database) as db:
            db.execute(
                "UPDATE tasks SET state = ?, error = ?, result = ?, answered_at = ? WHERE id = ?",
                ("failed" if error else "done", error, saved, _now(), task_id),
            )

    def fail_interrupted(self) -> None:
        """A look that was running when the program stopped can be started again."""
        with connect(self.database) as db:
            db.execute(
                "UPDATE tasks SET state = 'failed', error = 'interrupted' WHERE state = 'running'"
            )

    def video(self, task_id: str) -> tuple[str, float, str]:
        """Returns the video name, its length and the manual."""
        with connect(self.database) as db:
            row = self._row(db, task_id)
        if row["video"] is None:
            raise LookupError("video")
        return row["video"], row["duration_s"], row["manual"]

    def _items(self, db: sqlite3.Connection, row: sqlite3.Row) -> list[Item]:
        if not row["result"]:
            return []
        result = EngineResult.model_validate_json(row["result"])
        seen = {o.observation_id: o for o in result.observations}
        key = (row["id"],)
        decisions = {
            d["candidate_id"]: Decision(
                kind=d["class"],
                reason=d["reason"],
                condition=d["condition"],
                omission_result=d["omission_result"],
            )
            for d in db.execute("SELECT * FROM decisions WHERE task_id = ?", key)
        }
        changes = {
            c["candidate_id"]: Change(
                new_text=c["new_text"], position=c["position"], approval=c["approval"]
            )
            for c in db.execute("SELECT * FROM changes WHERE task_id = ?", key)
        }
        items = []
        for candidate in result.candidates:
            o = seen.get(candidate.observation_id)
            items.append(
                Item(
                    candidate=candidate,
                    clip_ms=(o.start_ms, o.end_ms) if o else None,
                    seen=f"{o.object}: {o.action}" if o else None,
                    before=o.before if o else "",
                    after=o.after if o else "",
                    decision=decisions.get(candidate.candidate_id),
                    change=changes.get(candidate.candidate_id),
                )
            )
        return items

    def _guide(self, row: sqlite3.Row, items: list[Item]) -> Guide:
        """The original steps plus the approved changes. Nothing else can get in."""
        steps = []
        for step in split_steps(row["manual"]):
            main = Part(origin="original", text=step.text)
            before, after = [], []
            for item in items:
                change, decision = item.change, item.decision
                if item.candidate.step_id != step.step_id or not change or not decision:
                    continue
                if change.approval != "approved":
                    continue
                part = Part(
                    origin="added",
                    text=change.new_text,
                    reason=decision.reason,
                    condition=decision.condition if decision.kind == "conditional" else "",
                    omission_result=decision.omission_result,
                    clip_ms=item.clip_ms,
                )
                replaces = item.candidate.kind == "conflict" and decision.kind == "required"
                if replaces and main.origin == "original":
                    main = part.model_copy(update={"origin": "replaced"})
                else:
                    (before if change.position == "before" else after).append(part)
            steps.append(GuideStep(step_id=step.step_id, parts=[*before, main, *after]))
        result = json.loads(row["result"]) if row["result"] else {}
        return Guide(
            title=row["title"],
            success_rule=row["success_rule"],
            mock=result.get("mock", False),
            steps=steps,
        )

    def view(self, task_id: str) -> TaskView:
        with connect(self.database) as db:
            row = self._row(db, task_id)
            items = self._items(db, row)
            last = db.execute(
                "SELECT version, content FROM guides WHERE task_id = ?"
                " ORDER BY version DESC LIMIT 1",
                (task_id,),
            ).fetchone()
        result = json.loads(row["result"]) if row["result"] else {}
        current = self._guide(row, items).model_dump_json()
        return TaskView(
            id=row["id"],
            title=row["title"],
            success_rule=row["success_rule"],
            steps=split_steps(row["manual"]),
            state=row["state"],
            error=row["error"],
            duration_s=row["duration_s"],
            outcome=result.get("status") if row["state"] == "done" else None,
            mock=result.get("mock", False),
            example=bool(row["example"]),
            model=result.get("model"),
            answered_at=row["answered_at"],
            items=items,
            guide_id=row["guide_id"],
            guide_version=last["version"] if last else None,
            guide_outdated=bool(last) and last["content"] != current,
        )

    def _item(self, db: sqlite3.Connection, task_id: str, candidate_id: str) -> Item:
        items = self._items(db, self._row(db, task_id))
        for item in items:
            if item.candidate.candidate_id == candidate_id:
                return item
        raise LookupError(candidate_id)

    def answer(self, task_id: str, candidate_id: str, decision: Decision) -> TaskView:
        """Save an answer. Any approval of this change is taken back, because it may differ."""
        if decision.kind == "required" and not decision.reason:
            raise TaskError("reason_needed")
        if decision.kind == "conditional" and not decision.condition:
            raise TaskError("condition_needed")
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            item = self._item(db, task_id, candidate_id)
            db.execute(
                "INSERT OR REPLACE INTO decisions VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    candidate_id,
                    decision.kind,
                    decision.reason,
                    decision.condition,
                    decision.omission_result,
                    _now(),
                ),
            )
            if decision.kind in ("required", "conditional"):
                change = item.change or Change(
                    new_text=item.candidate.instruction, approval="pending"
                )
                self._save_change(
                    db, task_id, candidate_id, change.model_copy(update={"approval": "pending"})
                )
            else:
                key = (task_id, candidate_id)
                db.execute("DELETE FROM changes WHERE task_id = ? AND candidate_id = ?", key)
        return self.view(task_id)

    @staticmethod
    def _save_change(
        db: sqlite3.Connection, task_id: str, candidate_id: str, change: Change
    ) -> None:
        db.execute(
            "INSERT OR REPLACE INTO changes VALUES (?, ?, ?, ?, ?, ?)",
            (task_id, candidate_id, change.new_text, change.position, change.approval, _now()),
        )

    def change(self, task_id: str, candidate_id: str, change: Change) -> TaskView:
        """The text and its approval always arrive together, so only seen text is approved."""
        if change.approval == "approved" and not change.new_text:
            raise TaskError("text_needed")
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            if self._item(db, task_id, candidate_id).change is None:
                raise TaskError("not_proposed")
            self._save_change(db, task_id, candidate_id, change)
        return self.view(task_id)

    def publish(self, task_id: str) -> TaskView:
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._row(db, task_id)
            if row["state"] != "done":
                raise TaskError("not_done")
            content = self._guide(row, self._items(db, row)).model_dump_json()
            last = db.execute(
                "SELECT version, content FROM guides WHERE task_id = ?"
                " ORDER BY version DESC LIMIT 1",
                (task_id,),
            ).fetchone()
            if last is None or last["content"] != content:
                version = last["version"] + 1 if last else 1
                db.execute(
                    "INSERT INTO guides VALUES (?, ?, ?, ?)", (task_id, version, _now(), content)
                )
        return self.view(task_id)

    def guide(self, guide_id: str) -> tuple[Guide, int, str | None]:
        """The newest published guide, its version and the video name."""
        with connect(self.database) as db:
            db.row_factory = sqlite3.Row
            row = db.execute(
                "SELECT version, content, video FROM guides JOIN tasks ON tasks.id = task_id"
                " WHERE guide_id = ? ORDER BY version DESC LIMIT 1",
                (guide_id,),
            ).fetchone()
        if row is None:
            raise LookupError(guide_id)
        return Guide.model_validate_json(row["content"]), row["version"], row["video"]
