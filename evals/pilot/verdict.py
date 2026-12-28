from typing import Literal

Judgement = Literal["correct", "wrong", "cannot_tell"]
NOT_MEASURED = "미측정"


def outcome(case: dict, judgement: Judgement | None) -> str:
    """found, missed, input_failed or undecided. Only a person can say found or missed."""
    if not case["answer_text"]:
        return "input_failed"
    if judgement == "correct":
        return "found"
    if judgement == "wrong":
        # A wrong answer proves nothing about the model if the video never reached it.
        return "input_failed" if case["media_received"] is False else "missed"
    return "undecided"


def decide(run: dict, judgements: dict[str, Judgement]) -> dict:
    if run["mock"]:
        return {"decision": NOT_MEASURED, "outcomes": {}}
    outcomes = {c["id"]: outcome(c, judgements.get(c["id"])) for c in run["cases"]}
    paper = outcomes["paper_fold"]
    if paper == "found":
        decision = "go_to_stage_2"
    elif "undecided" in outcomes.values():
        decision = "needs_judgement"
    elif paper == "input_failed":
        decision = "fix_input"
    elif "found" in outcomes.values():
        decision = "change_paper_video"
    elif "input_failed" in outcomes.values():
        decision = "fix_input"
    else:
        decision = "stop_model_missed_all"
    return {"decision": decision, "outcomes": outcomes}
