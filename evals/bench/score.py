"""Counting and the decision. The pass marks here are fixed and must not be changed."""

from typing import Literal

from pydantic import BaseModel

from app.engine.models import Method
from evals.pilot.verdict import NOT_MEASURED

GROUNDED_MIN = 28
LEAD_OVER_TEXT = 6
NEEDLESS_MAX = 20
D_LEAD_OVER_S = 4
DELETED_CASES = 40
# After this many misses, 28 of 40 can no longer be reached.
FUTILE_MISSES = DELETED_CASES - GROUNDED_MIN + 1

# The method gave a real answer, even if it asked nothing.
ANSWERED = ("ok", "no_candidate", "not_visible")
METHODS: tuple[Method, ...] = ("text_only", "S", "D")
Decision = Literal["S", "D", "retest_once", "switch_project", "미측정"]


class Judgement(BaseModel):
    """One question, judged by a person who does not see the method."""

    hit: bool | None = None
    # Other actions in the question that nobody needed to ask about.
    needless: int = 0
    # Asked only for hits that came with a time.
    grounded: bool | None = None


class Tally(BaseModel):
    deleted_done: int = 0
    normal_done: int = 0
    action_hits: int = 0
    grounded_hits: int = 0
    grounded_misses: int = 0
    needless_normal: int = 0
    needless_deleted: int = 0
    questions_deleted: int = 0
    nothing_visible: int = 0
    failed: int = 0
    unjudged: int = 0


def tally(cases: list[dict]) -> Tally:
    """Count one method. Each case: kind, status, needs_time, judgements (None if missing)."""
    t = Tally()
    for case in cases:
        if case["kind"] == "habit":
            continue
        # A failed call is not the same as asking nothing, so it is never scored.
        if case["status"] not in ANSWERED:
            t.failed += 1
            continue
        judged: list[Judgement | None] = case["judgements"]
        deleted = case["kind"] == "deleted"
        open_items = [
            j
            for j in judged
            if j is None
            or (deleted and j.hit is None)
            or (deleted and j.hit and case["needs_time"] and j.grounded is None)
        ]
        if open_items:
            t.unjudged += 1
            continue
        t.nothing_visible += case["status"] == "not_visible"
        needless = sum(j.needless for j in judged)
        if not deleted:
            t.normal_done += 1
            t.needless_normal += needless
            continue
        t.deleted_done += 1
        t.needless_deleted += needless
        t.questions_deleted += len(judged)
        # Asking about the same action twice still counts once.
        t.action_hits += any(j.hit for j in judged)
        grounded = any(j.hit and j.grounded for j in judged)
        t.grounded_hits += grounded
        t.grounded_misses += not grounded
    return t


def passes(video: Tally, text_only: Tally) -> bool:
    return (
        video.grounded_hits >= GROUNDED_MIN
        and video.action_hits - text_only.action_hits >= LEAD_OVER_TEXT
        and video.needless_normal <= NEEDLESS_MAX
    )


def is_futile(tallies: dict[str, Tally]) -> bool:
    """True when neither video method can reach 28 any more."""
    return all(tallies[m].grounded_misses >= FUTILE_MISSES for m in ("S", "D"))


def decide(tallies: dict[str, Tally], round_number: Literal[1, 2]) -> tuple[Decision, str]:
    """Return the decision and a short reason."""
    if is_futile(tallies):
        return "switch_project", "stopped early: neither method can reach 28 of 40"
    for name in METHODS:
        t = tallies[name]
        if (t.deleted_done, t.normal_done, t.failed, t.unjudged) != (DELETED_CASES, 20, 0, 0):
            done = f"{t.deleted_done}/40 deletion and {t.normal_done}/20 normal cases scored"
            return NOT_MEASURED, f"{name}: {done}, {t.failed} failed, {t.unjudged} not judged"
    text_only, s, d = (tallies[m] for m in METHODS)
    if s.grounded_hits < GROUNDED_MIN and d.grounded_hits < GROUNDED_MIN:
        return "switch_project", "both methods found fewer than 28 with evidence"
    s_passes, d_passes = passes(s, text_only), passes(d, text_only)
    if s_passes and d_passes:
        if d.grounded_hits - s.grounded_hits >= D_LEAD_OVER_S:
            return "D", "both pass and D found at least 4 more"
        return "S", "both pass and D did not find 4 more"
    if s_passes or d_passes:
        return ("S" if s_passes else "D"), "the only method that meets all three conditions"
    if round_number == 2:
        return "switch_project", "no method passed the second test"
    return "retest_once", "28 or more were found, but no method meets all three conditions"
