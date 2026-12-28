import pytest

from evals.bench.score import Judgement, Tally, decide, tally
from evals.pilot.verdict import NOT_MEASURED


def full(grounded, action=None, needless=0, **changes):
    action = grounded if action is None else action
    values = {
        "deleted_done": 40,
        "normal_done": 20,
        "action_hits": action,
        "grounded_hits": grounded,
        "grounded_misses": 40 - grounded,
        "needless_normal": needless,
    }
    return Tally(**values | changes)


def choose(text, s, d, round_number=1):
    return decide({"text_only": full(0, text), "S": s, "D": d}, round_number)[0]


@pytest.mark.parametrize(
    ("text", "s", "d", "decision"),
    [
        (0, full(27), full(27), "switch_project"),
        (10, full(30), full(20), "S"),
        (10, full(20), full(30), "D"),
        (10, full(29), full(33), "D"),
        (10, full(36), full(32), "S"),
        (10, full(29), full(32), "S"),
        (29, full(30), full(20), "retest_once"),
        (24, full(30), full(20), "S"),
        (25, full(30), full(20), "retest_once"),
        (10, full(30, needless=20), full(20), "S"),
        (10, full(30, needless=21), full(20), "retest_once"),
        # The best numbers of different methods are never combined.
        (24, full(28, 28), full(20, 40), "retest_once"),
    ],
)
def test_decisions(text, s, d, decision):
    assert choose(text, s, d) == decision


def test_the_second_test_never_asks_for_a_third():
    assert choose(29, full(30), full(20), 2) == "switch_project"
    assert choose(10, full(30), full(20), 2) == "S"


@pytest.mark.parametrize(
    "change",
    [
        {"deleted_done": 39},
        {"normal_done": 19},
        {"unjudged": 1},
        {"failed": 1},
    ],
)
@pytest.mark.parametrize("method", ["text_only", "S", "D"])
def test_an_incomplete_test_is_not_measured(method, change):
    tallies = {"text_only": full(0, 10), "S": full(30), "D": full(30)}
    tallies[method] = tallies[method].model_copy(update=change)
    assert decide(tallies, 1)[0] == NOT_MEASURED


def test_early_stop_needs_both_methods():
    def partial(misses):
        return Tally(deleted_done=misses, grounded_misses=misses)

    def after(s, d):
        return decide({"text_only": Tally(), "S": partial(s), "D": partial(d)}, 1)

    decision, reason = after(13, 13)
    assert decision == "switch_project" and "early" in reason
    assert after(13, 12)[0] == after(12, 13)[0] == NOT_MEASURED


def case(kind="deleted", status="ok", needs_time=True, judgements=()):
    return {
        "kind": kind,
        "status": status,
        "needs_time": needs_time,
        "judgements": list(judgements),
    }


def test_two_hits_in_one_case_count_once():
    hit = Judgement(hit=True, grounded=True)
    t = tally([case(judgements=[hit, hit, Judgement(hit=False, needless=1)])])
    assert (t.action_hits, t.grounded_hits, t.needless_deleted) == (1, 1, 1)


def test_text_only_hits_need_no_time_and_have_no_evidence():
    t = tally([case(needs_time=False, judgements=[Judgement(hit=True)])])
    assert (t.deleted_done, t.action_hits, t.grounded_hits) == (1, 1, 0)


def test_failures_are_not_silence():
    t = tally(
        [case("normal", "timeout"), case("normal", "no_candidate"), case(status="format_error")]
    )
    assert (t.failed, t.normal_done, t.deleted_done) == (2, 1, 0)


def test_open_judgements_are_not_scored():
    waiting = [None, Judgement(), Judgement(hit=True)]
    t = tally([case(judgements=[j]) for j in waiting] + [case("normal", judgements=[None])])
    assert (t.unjudged, t.deleted_done, t.normal_done) == (4, 0, 0)


def test_needless_questions_are_counted_one_by_one():
    questions = [Judgement(needless=2), Judgement(needless=1)]
    assert tally([case("normal", judgements=questions)]).needless_normal == 3


def test_habit_clips_are_left_out():
    assert tally([case("habit", judgements=[Judgement(needless=3)])]) == Tally()
