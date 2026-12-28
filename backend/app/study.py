"""The test with beginners: half get the original manual and full video, half get the guide.

Names and contact details are never asked for. A withdrawal deletes everything about a person.
"""

import hashlib
import json
import random
import secrets
import sqlite3
import time
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import mean
from typing import Literal

from pydantic import BaseModel, Field

from app.db import connect
from app.tasks import Guide, GuideStep, Part, TaskError, Tasks

STUDY_SCHEMA = """
CREATE TABLE IF NOT EXISTS studies (
    id TEXT PRIMARY KEY,
    grader_key TEXT NOT NULL UNIQUE,
    task_id TEXT NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    rehearsal INTEGER NOT NULL,
    limit_s INTEGER NOT NULL,
    delete_by TEXT NOT NULL,
    guide TEXT NOT NULL,
    baseline TEXT NOT NULL,
    seed TEXT NOT NULL,
    assigned TEXT NOT NULL DEFAULT '{}',
    withdrawn INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS people (
    code TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies (id) ON DELETE CASCADE,
    session TEXT,
    experience TEXT,
    device TEXT,
    grp TEXT,
    started_at REAL,
    elapsed_s REAL,
    late_report INTEGER,
    outcome TEXT,
    answers TEXT,
    photo_top BLOB,
    photo_angle BLOB,
    grade TEXT
);
"""

Group = Literal["control", "treatment"]
Outcome = Literal["done", "gave_up", "timeout"]
Grade = Literal["complete", "incomplete", "unclear"]
Photo = Literal["top", "angle"]
BLOCK = ["control", "control", "treatment", "treatment"]
# A report may arrive later than the limit when the connection was lost.
GRACE_S = 15 * 60
CLOCK_TOLERANCE_S = 5


class StudyInput(BaseModel):
    limit_s: int = Field(ge=60, le=7200)
    people: int = Field(ge=2, le=60)
    delete_by: date
    # Practice runs are counted apart and never shown as a result.
    rehearsal: bool


class StartInput(BaseModel):
    session: str = Field(min_length=20, max_length=100)
    consent: Literal[True]
    first_time: Literal[True]
    experience: Literal["little", "often"]
    device: Literal["phone", "computer"]


class FinishInput(BaseModel):
    session: str
    outcome: Outcome
    elapsed_s: float = Field(ge=0, allow_inf_nan=False)


class Answers(BaseModel):
    help: bool
    refolds: int = Field(ge=0, le=999)
    questions: int = Field(ge=0, le=999)
    late_mistake: bool
    device_problem: bool


class Person(BaseModel):
    """What the counting needs to know about one person who started."""

    group: Group
    experience: str = "little"
    outcome: Literal["running", "done", "gave_up", "timeout", "lost"]
    elapsed_s: float | None = None
    late_report: bool = False
    answers: Answers | None = None
    has_photos: bool = False
    grade: Grade | None = None


class Point(BaseModel):
    seconds: float
    success: bool
    unverified: bool


class GroupResult(BaseModel):
    people: int
    successes: int
    # Success and no help: the real time. Everything else: the time limit.
    mean_s: float | None
    # The same without the people whose result could not be checked.
    mean_checked_s: float | None
    points: list[Point]
    outcomes: dict[str, int]
    helped: int
    unverified: int
    device_problems: int
    late_reports: int
    late_mistakes: int
    refolds: list[int]
    questions: list[int]


def summarize(people: list[Person], limit_s: int) -> dict[Group, GroupResult]:
    """The main number is the mean finishing time with the limit applied."""
    results = {}
    for group in ("control", "treatment"):
        rows = [p for p in people if p.group == group]
        points = []
        for p in rows:
            finished = p.outcome == "done" and p.elapsed_s is not None and p.elapsed_s <= limit_s
            # Without photos, a clear picture or the answers nobody can say whether it worked.
            checked = p.has_photos and p.grade in ("complete", "incomplete") and p.answers
            success = bool(finished and checked and p.grade == "complete" and not p.answers.help)
            points.append(
                Point(
                    seconds=p.elapsed_s if success else limit_s,
                    success=success,
                    unverified=bool(finished and not checked),
                )
            )
        answers = [p.answers for p in rows if p.answers]
        seconds = [p.seconds for p in points]
        sure = [p.seconds for p in points if not p.unverified]
        results[group] = GroupResult(
            people=len(rows),
            successes=sum(p.success for p in points),
            mean_s=mean(seconds) if seconds else None,
            mean_checked_s=mean(sure) if sure else None,
            points=sorted(points, key=lambda p: p.seconds),
            outcomes=dict(Counter(p.outcome for p in rows)),
            helped=sum(a.help for a in answers),
            unverified=sum(p.unverified for p in points),
            device_problems=sum(a.device_problem for a in answers),
            late_reports=sum(p.late_report for p in rows),
            late_mistakes=sum(a.late_mistake for a in answers),
            refolds=sorted(a.refolds for a in answers),
            questions=sorted(a.questions for a in answers),
        )
    return results


class Overview(BaseModel):
    id: str
    grader_key: str
    title: str
    limit_s: int
    delete_by: str
    rehearsal: bool
    mock: bool
    codes: list[dict[str, str]]
    withdrawn: int
    ungraded: int
    # None until everyone has finished and every photo is graded.
    results: dict[Group, GroupResult] | None


class Trial(BaseModel):
    title: str
    success_rule: str
    limit_s: int
    delete_by: str
    rehearsal: bool
    state: Literal["new", "running", "finished", "in_use", "over"]
    elapsed_s: float | None = None
    outcome: str | None = None
    answered: bool = False
    photos: list[Photo] = []
    retake: bool = False
    # Only while the timer runs. Says nothing about the group.
    steps: list[GuideStep] | None = None
    full_video: bool = False
    mock: bool = False


class Studies:
    def __init__(self, database: Path) -> None:
        self.database = database
        Tasks(database)
        with connect(database) as db:
            db.executescript(STUDY_SCHEMA)

    def _study(self, db: sqlite3.Connection, column: str, value: str) -> sqlite3.Row:
        db.row_factory = sqlite3.Row
        row = db.execute(f"SELECT * FROM studies WHERE {column} = ?", (value,)).fetchone()
        if row is None:
            raise LookupError(value)
        return row

    def _person(self, db: sqlite3.Connection, code: str, session: str) -> sqlite3.Row:
        """Only the browser that started may continue."""
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM people WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise LookupError(code)
        if not row["session"] or not secrets.compare_digest(row["session"], session):
            raise TaskError("code_in_use" if row["session"] else "not_started")
        return row

    def _add_people(self, db: sqlite3.Connection, study_id: str, count: int) -> None:
        rows = [(secrets.token_urlsafe(9), study_id) for _ in range(count)]
        db.executemany("INSERT INTO people (code, study_id) VALUES (?, ?)", rows)

    def create(self, task_id: str, new: StudyInput) -> str:
        view = Tasks(self.database).view(task_id)
        if view.guide_version is None or view.guide_outdated:
            raise TaskError("guide_needed")
        guide, _, _ = Tasks(self.database).guide(view.guide_id)
        if guide.mock and not new.rehearsal:
            raise TaskError("mock_guide")
        if not any(p.origin != "original" for s in guide.steps for p in s.parts):
            raise TaskError("same_material")
        if new.delete_by <= date.today():
            raise TaskError("date_passed")
        original = [
            GuideStep(step_id=s.step_id, parts=[Part(origin="original", text=s.text)])
            for s in view.steps
        ]
        study_id = secrets.token_urlsafe(16)
        with connect(self.database) as db:
            db.execute(
                "INSERT INTO studies (id, grader_key, task_id, created_at, rehearsal, limit_s,"
                " delete_by, guide, baseline, seed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    study_id,
                    secrets.token_urlsafe(16),
                    task_id,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                    new.rehearsal,
                    new.limit_s,
                    new.delete_by.isoformat(),
                    guide.model_dump_json(),
                    guide.model_copy(update={"steps": original}).model_dump_json(),
                    secrets.token_hex(16),
                ),
            )
            self._add_people(db, study_id, new.people)
        return study_id

    def add_people(self, study_id: str, count: int) -> None:
        with connect(self.database) as db:
            self._study(db, "id", study_id)
            self._add_people(db, study_id, count)

    def delete(self, study_id: str) -> None:
        with connect(self.database) as db:
            self._study(db, "id", study_id)
            db.execute("DELETE FROM studies WHERE id = ?", (study_id,))

    def delete_old_photos(self) -> None:
        with connect(self.database) as db:
            db.execute(
                "UPDATE people SET photo_top = NULL, photo_angle = NULL WHERE study_id IN"
                " (SELECT id FROM studies WHERE delete_by < ?)",
                (date.today().isoformat(),),
            )

    @staticmethod
    def _outcome(row: sqlite3.Row, limit_s: int) -> str:
        if row["outcome"]:
            return row["outcome"]
        waited = time.time() - row["started_at"]
        return "running" if waited <= limit_s + GRACE_S else "lost"

    def _read_person(self, row: sqlite3.Row, limit_s: int) -> Person:
        answers = Answers.model_validate_json(row["answers"]) if row["answers"] else None
        return Person(
            group=row["grp"],
            experience=row["experience"],
            outcome=self._outcome(row, limit_s),
            elapsed_s=row["elapsed_s"],
            late_report=bool(row["late_report"]),
            answers=answers,
            # A graded photo may already have been deleted on time.
            has_photos=bool(row["photo_top"] and row["photo_angle"]) or row["grade"] is not None,
            grade=row["grade"],
        )

    def overview(self, study_id: str) -> Overview:
        self.delete_old_photos()
        with connect(self.database) as db:
            study = self._study(db, "id", study_id)
            rows = db.execute(
                "SELECT * FROM people WHERE study_id = ? ORDER BY rowid", (study_id,)
            ).fetchall()
        started = [self._read_person(r, study["limit_s"]) for r in rows if r["session"]]
        ungraded = sum(p.outcome == "done" and p.has_photos and not p.grade for p in started)
        ready = started and not ungraded and all(p.outcome != "running" for p in started)
        guide = Guide.model_validate_json(study["guide"])
        return Overview(
            id=study["id"],
            grader_key=study["grader_key"],
            title=guide.title,
            limit_s=study["limit_s"],
            delete_by=study["delete_by"],
            rehearsal=bool(study["rehearsal"]),
            mock=guide.mock,
            # No group here: whoever sends the links should not know it.
            codes=[
                {
                    "code": r["code"],
                    "state": self._outcome(r, study["limit_s"]) if r["session"] else "new",
                }
                for r in rows
            ],
            withdrawn=study["withdrawn"],
            ungraded=ungraded,
            results=summarize(started, study["limit_s"]) if ready else None,
        )

    # --- One participant ---

    def trial(self, code: str, session: str) -> Trial:
        with connect(self.database) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM people WHERE code = ?", (code,)).fetchone()
            if row is None:
                raise LookupError(code)
            study = self._study(db, "id", row["study_id"])
        guide = Guide.model_validate_json(study["guide"])
        trial = Trial(
            title=guide.title,
            success_rule=guide.success_rule,
            limit_s=study["limit_s"],
            delete_by=study["delete_by"],
            rehearsal=bool(study["rehearsal"]),
            state="new",
        )
        if not row["session"]:
            if study["delete_by"] < date.today().isoformat():
                trial.state = "over"
            return trial
        if not secrets.compare_digest(row["session"], session):
            trial.state = "in_use"
            return trial
        if row["outcome"]:
            trial.state = "finished"
            trial.outcome = row["outcome"]
            trial.answered = row["answers"] is not None
            trial.photos = [name for name in ("top", "angle") if row[f"photo_{name}"]]
            trial.retake = row["grade"] == "unclear"
            return trial
        trial.state = "running"
        trial.elapsed_s = time.time() - row["started_at"]
        control = row["grp"] == "control"
        material = Guide.model_validate_json(study["baseline"]) if control else guide
        trial.steps, trial.full_video, trial.mock = material.steps, control, guide.mock
        return trial

    def start(self, code: str, new: StartInput) -> Trial:
        """Choose the group now. Sending the same start again changes nothing."""
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM people WHERE code = ?", (code,)).fetchone()
            if row is None:
                raise LookupError(code)
            if row["session"] and not secrets.compare_digest(row["session"], new.session):
                raise TaskError("code_in_use")
            if not row["session"]:
                study = self._study(db, "id", row["study_id"])
                if study["delete_by"] < date.today().isoformat():
                    raise TaskError("study_over")
                # Blocks of four inside each experience level keep the groups balanced.
                assigned = json.loads(study["assigned"])
                number = assigned.get(new.experience, 0)
                block = BLOCK.copy()
                seed = f"{study['seed']}|{new.experience}|{number // len(BLOCK)}"
                random.Random(seed).shuffle(block)
                assigned[new.experience] = number + 1
                db.execute(
                    "UPDATE studies SET assigned = ? WHERE id = ?",
                    (json.dumps(assigned), study["id"]),
                )
                db.execute(
                    "UPDATE people SET session = ?, experience = ?, device = ?, grp = ?,"
                    " started_at = ? WHERE code = ?",
                    (
                        new.session,
                        new.experience,
                        new.device,
                        block[number % len(BLOCK)],
                        time.time(),
                        code,
                    ),
                )
        return self.trial(code, new.session)

    def finish(self, code: str, new: FinishInput) -> Trial:
        """The first report counts. The time is when the button was pressed, not when it arrived."""
        with connect(self.database) as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._person(db, code, new.session)
            if not row["outcome"]:
                study = self._study(db, "id", row["study_id"])
                passed = time.time() - row["started_at"]
                # A time longer than the one on the server is not possible.
                elapsed = min(new.elapsed_s, passed)
                outcome = new.outcome
                if outcome == "done" and elapsed > study["limit_s"]:
                    outcome = "timeout"
                late = passed - elapsed > CLOCK_TOLERANCE_S
                db.execute(
                    "UPDATE people SET outcome = ?, elapsed_s = ?, late_report = ? WHERE code = ?",
                    (outcome, elapsed, late, code),
                )
        return self.trial(code, new.session)

    def answer(self, code: str, session: str, answers: Answers) -> Trial:
        with connect(self.database) as db:
            if not self._person(db, code, session)["outcome"]:
                raise TaskError("not_finished")
            db.execute(
                "UPDATE people SET answers = ? WHERE code = ?", (answers.model_dump_json(), code)
            )
        return self.trial(code, session)

    def check_photo(self, code: str, session: str) -> None:
        with connect(self.database) as db:
            row = self._person(db, code, session)
        if not row["outcome"]:
            raise TaskError("not_finished")
        if row["grade"] in ("complete", "incomplete"):
            raise TaskError("already_graded")

    def save_photo(self, code: str, session: str, name: Photo, data: bytes) -> Trial:
        self.check_photo(code, session)
        with connect(self.database) as db:
            db.execute(f"UPDATE people SET photo_{name} = ? WHERE code = ?", (data, code))
            # A new photo is looked at again once both are new.
            db.execute("UPDATE people SET grade = NULL WHERE code = ?", (code,))
        return self.trial(code, session)

    def withdraw(self, code: str, session: str) -> None:
        """Delete the person completely. Only the number of withdrawals is kept."""
        with connect(self.database) as db:
            row = self._person(db, code, session)
            db.execute("DELETE FROM people WHERE code = ?", (code,))
            db.execute(
                "UPDATE studies SET withdrawn = withdrawn + 1 WHERE id = ?", (row["study_id"],)
            )

    def media(self, code: str, session: str) -> tuple[str, Guide]:
        """The video name, only while the timer runs."""
        with connect(self.database) as db:
            row = self._person(db, code, session)
            if row["outcome"]:
                raise LookupError("video")
            study = self._study(db, "id", row["study_id"])
        return Tasks(self.database).video(study["task_id"])[0], Guide.model_validate_json(
            study["guide"]
        )

    # --- Grading, without the group ---

    @staticmethod
    def _ref(study: sqlite3.Row, code: str) -> str:
        return hashlib.sha256(f"{study['seed']}|{code}".encode()).hexdigest()[:16]

    def _gradable(self, db: sqlite3.Connection, key: str) -> tuple[sqlite3.Row, dict]:
        study = self._study(db, "grader_key", key)
        rows = db.execute(
            "SELECT * FROM people WHERE study_id = ? AND outcome = 'done'"
            " AND photo_top IS NOT NULL AND photo_angle IS NOT NULL",
            (study["id"],),
        ).fetchall()
        return study, {self._ref(study, r["code"]): r for r in rows}

    def grading(self, key: str) -> dict:
        with connect(self.database) as db:
            study, rows = self._gradable(db, key)
        guide = Guide.model_validate_json(study["guide"])
        waiting = sorted(ref for ref, r in rows.items() if r["grade"] is None)
        return {
            "title": guide.title,
            "success_rule": guide.success_rule,
            "rehearsal": bool(study["rehearsal"]),
            "total": len(rows),
            "left": len(waiting),
            "ref": waiting[0] if waiting else None,
        }

    def photo(self, key: str, ref: str, name: Photo) -> bytes:
        with connect(self.database) as db:
            _, rows = self._gradable(db, key)
        if ref not in rows:
            raise LookupError(ref)
        return rows[ref][f"photo_{name}"]

    def grade(self, key: str, ref: str, grade: Grade) -> dict:
        with connect(self.database) as db:
            _, rows = self._gradable(db, key)
            if ref not in rows:
                raise LookupError(ref)
            db.execute("UPDATE people SET grade = ? WHERE code = ?", (grade, rows[ref]["code"]))
        return self.grading(key)
