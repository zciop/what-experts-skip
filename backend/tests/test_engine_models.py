import pytest
from engine_helpers import draft
from pydantic import ValidationError

from app.engine.manual import split_steps
from app.engine.models import Call, Draft, Drafts, EngineResult, parse_json


def test_split_steps_keeps_the_words():
    steps = split_steps("1. Fold both flaps in.\n\n2) Raise the walls.\n- 3 folds are enough.\n")
    assert [(s.step_id, s.text) for s in steps] == [
        ("s1", "Fold both flaps in."),
        ("s2", "Raise the walls."),
        ("s3", "3 folds are enough."),
    ]


@pytest.mark.parametrize("text", ["What if it is skipped?", "이걸 안 하면 어떻게 되나요?"])
def test_one_question_is_accepted(text):
    assert Draft(**draft(question=f" {text} ")).question == text


@pytest.mark.parametrize("text", ["Tuck it in.", "Why? What if not?", "Why\nnot?", "", "?" * 201])
def test_anything_else_is_refused(text):
    with pytest.raises(ValidationError):
        Draft(**draft(question=text))


def test_parse_json_reads_a_code_block_and_refuses_the_rest():
    assert parse_json('```json\n{"candidates": []}\n```', Drafts) == Drafts(candidates=[])
    for text in ("", "no json", "{}", '{"candidates": [1]}'):
        assert parse_json(text, Drafts) is None


def test_cost_is_unknown_if_one_call_is_unknown():
    def call(cost):
        empty = dict.fromkeys(
            ("error", "ledger_id", "prompt_tokens", "completion_tokens", "latency_ms")
        )
        return Call(purpose="p", status="ok", raw="", cost_usd=cost, **empty)

    def result(*costs):
        calls = [call(c) for c in costs]
        return EngineResult(method="D", status="ok", mock=False, model="m", calls=calls)

    assert result(0.1, 0.2).cost_usd == pytest.approx(0.3)
    assert result(0.1, None).cost_usd is None
    assert result().cost_usd is None
