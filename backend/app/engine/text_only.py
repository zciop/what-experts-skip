"""Method T: the manual alone. Shows how much can be guessed without the video."""

from app.engine.ask import EngineStop, ask
from app.engine.manual import split_steps
from app.engine.models import Drafts, EngineResult
from app.engine.prompts import CANDIDATE_FORM, GAP_RULES
from app.engine.select import filter_drafts, to_candidates
from app.media import text_part
from app.nebius import NebiusClient

PROMPT = f"""\
A person wrote this manual for a hands-on task. Find actions a beginner needs that it leaves out.

{GAP_RULES}
Answer with JSON only: {{"candidates": [{CANDIDATE_FORM % ""}]}}

Manual:
"""


def run_text_only(client: NebiusClient, manual: str) -> EngineResult:
    steps = split_steps(manual)
    result = EngineResult(
        method="text_only", status="ok", mock=client.mock, model=client.settings.nebius_model
    )
    manual_json = "\n".join(step.model_dump_json() for step in steps)
    try:
        answer = ask(client, "engine:T", [text_part(PROMPT + manual_json)], Drafts, result.calls)
    except EngineStop as stop:
        result.status = stop.status
        return result
    drafts, result.dropped = filter_drafts(answer.candidates, steps, None)
    result.candidates, over = to_candidates(drafts, None)
    result.dropped += over
    result.status = "ok" if result.candidates else "no_candidate"
    return result
