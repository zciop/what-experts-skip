"""Rules that are the same for every method."""

import re

from app.engine.models import Candidate, Draft, Dropped, Observation, SeenAction, Step

MAX_CANDIDATES = 3
_ORDER = {"high": 0, "medium": 1, "low": 2}


def usable_observations(
    seen: list[SeenAction], duration_s: float
) -> tuple[dict[int, Observation], list[Dropped]]:
    """Keep what is visible and inside the video. Keys are positions in the model's list."""
    kept, dropped = {}, []
    for index, item in enumerate(seen):
        if item.visibility == "not_visible":
            dropped.append(Dropped(action=item.action, reason="not_visible"))
        elif not 0 <= item.start_s <= item.end_s <= duration_s:
            dropped.append(Dropped(action=item.action, reason="time_outside_video"))
        else:
            kept[index] = Observation(
                observation_id=f"o{index + 1}",
                start_ms=round(item.start_s * 1000),
                end_ms=round(item.end_s * 1000),
                object=item.object,
                action=item.action,
                before=item.before,
                after=item.after,
                visibility=item.visibility,
            )
    return kept, dropped


def filter_drafts(
    drafts: list[Draft], steps: list[Step], observations: dict[int, Observation] | None
) -> tuple[list[Draft], list[Dropped]]:
    """Best first. observations is None for the text-only method, which has no video."""
    step_ids = {s.step_id for s in steps}
    seen_actions: set[str] = set()
    seen_observations: set[int] = set()
    kept, dropped = [], []
    # sorted() keeps the model's order when two drafts are equally strong.
    for draft in sorted(drafts, key=lambda d: (_ORDER[d.impact], _ORDER[d.certainty])):
        words = re.sub(r"\W+", " ", f"{draft.object} {draft.action}".casefold()).strip()
        reason = None
        if draft.relation not in ("missing", "conflict"):
            reason = draft.relation
        elif draft.step_id not in step_ids:
            reason = "unknown_step"
        elif observations is not None and draft.observation not in observations:
            reason = "no_visible_evidence"
        elif words in seen_actions or draft.observation in seen_observations:
            reason = "duplicate"
        if reason:
            dropped.append(Dropped(action=draft.action, reason=reason))
            continue
        kept.append(draft)
        seen_actions.add(words)
        if draft.observation is not None:
            seen_observations.add(draft.observation)
    return kept, dropped


def to_candidates(
    drafts: list[Draft], observations: dict[int, Observation] | None
) -> tuple[list[Candidate], list[Dropped]]:
    """Take at most three. Never fills empty places."""
    chosen = [
        Candidate(
            candidate_id=f"c{rank}",
            observation_id=observations[d.observation].observation_id if observations else None,
            step_id=d.step_id,
            kind=d.relation,
            object=d.object,
            action=d.action,
            question=d.question,
            instruction=" ".join(d.instruction.split()),
            certainty=d.certainty,
            rank=rank,
        )
        for rank, d in enumerate(drafts[:MAX_CANDIDATES], 1)
    ]
    over = [Dropped(action=d.action, reason="over_limit") for d in drafts[MAX_CANDIDATES:]]
    return chosen, over
