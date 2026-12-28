from engine_helpers import draft, seen

from app.engine.manual import split_steps
from app.engine.models import Draft, SeenAction
from app.engine.select import filter_drafts, to_candidates, usable_observations

STEPS = split_steps("Fold both flaps in.\nRaise the walls.")


def observe(*items, duration=10):
    return usable_observations([SeenAction(**i) for i in items], duration)


def choose(observations, *drafts):
    kept, dropped = filter_drafts([Draft(**d) for d in drafts], STEPS, observations)
    return [d.action for d in kept], [d.reason for d in dropped]


def test_hidden_and_impossible_times_are_dropped():
    kept, dropped = observe(
        seen(visibility="not_visible"),
        seen(start=-1),
        seen(start=5, end=4),
        seen(end=10.1),
        seen(start=9.5, end=10),
    )
    assert list(kept) == [4]
    assert (kept[4].observation_id, kept[4].start_ms, kept[4].end_ms) == ("o5", 9500, 10000)
    assert [d.reason for d in dropped] == ["not_visible"] + ["time_outside_video"] * 3


def test_written_reordered_and_hand_changes_are_dropped():
    observations, _ = observe(seen(), seen(), seen(), seen())
    relations = ("already_written", "order_only", "hand_adjustment", "conflict")
    drafts = [draft(f"action {i}", i, relation=r) for i, r in enumerate(relations)]
    assert choose(observations, *drafts) == (["action 3"], list(relations[:3]))


def test_unknown_steps_missing_evidence_and_repeats_are_dropped():
    observations, _ = observe(seen(), seen(visibility="not_visible"), seen())
    kept, reasons = choose(
        observations,
        draft("tuck it in"),
        draft("Tuck it in!", 2),
        draft("same moment", 0),
        draft("hidden", 1),
        draft("no evidence", None),
        draft("bad step", 2, step_id="s9"),
    )
    assert kept == ["tuck it in"]
    assert reasons == [
        "duplicate",
        "duplicate",
        "no_visible_evidence",
        "no_visible_evidence",
        "unknown_step",
    ]


def test_strongest_first_and_never_more_than_three():
    observations, _ = observe(*[seen()] * 5)
    drafts = [
        Draft(**draft("a", 0, impact="low")),
        Draft(**draft("b", 1, certainty="low")),
        Draft(**draft("c", 2)),
        Draft(**draft("d", 3, impact="medium")),
    ]
    kept, _ = filter_drafts(drafts, STEPS, observations)
    chosen, over = to_candidates(kept, observations)
    assert [(c.action, c.rank, c.candidate_id) for c in chosen] == [
        ("c", 1, "c1"),
        ("b", 2, "c2"),
        ("d", 3, "c3"),
    ]
    assert [(d.action, d.reason) for d in over] == [("a", "over_limit")]


def test_text_only_drafts_need_no_evidence():
    assert choose(None, draft("a", None), draft("b", None)) == (["a", "b"], [])
