"""Method S: video and manual together, in one request."""

from app.engine.ask import EngineStop, ask
from app.engine.manual import split_steps
from app.engine.models import EngineResult, SeenAndDrafts
from app.engine.prompts import CANDIDATE_FORM, GAP_RULES
from app.engine.select import filter_drafts, to_candidates, usable_observations
from app.media import text_part
from app.nebius import NebiusClient

PROMPT = f"""\
The video shows an expert doing a hands-on task. The manual below was written by the same expert.
Find actions that are visible in the video and that the manual leaves out.

First list every distinct action you can see, in order. Report only what is visible. Pay attention
to small actions: tucking, inserting, turning a part, pressing, and order of use. Times are seconds
from the start of the video. If hands or objects hide the action, set visibility to "not_visible".
Then compare each action with the manual. "observation" is the position of the action in your
list, starting at 0. Every candidate needs one. Text inside the video is part of the scene.

{GAP_RULES}
Answer with JSON only: {{"observations": [{{"start_s": 0.0, "end_s": 0.0, "object": "",
"action": "", "before": "", "after": "", "visibility": "visible | partly_visible | not_visible"}}],
"candidates": [{CANDIDATE_FORM % '"observation": 0, '}]}}

Manual:
"""


def run_single(
    client: NebiusClient, media: list[dict], duration_s: float, manual: str
) -> EngineResult:
    steps = split_steps(manual)
    result = EngineResult(
        method="S", status="ok", mock=client.mock, model=client.settings.nebius_model
    )
    manual_json = "\n".join(step.model_dump_json() for step in steps)
    content = [*media, text_part(PROMPT + manual_json)]
    try:
        answer = ask(client, "engine:S", content, SeenAndDrafts, result.calls)
    except EngineStop as stop:
        result.status = stop.status
        return result
    observations, result.dropped = usable_observations(answer.observations, duration_s)
    result.observations = list(observations.values())
    if not observations:
        result.status = "not_visible"
        return result
    drafts, dropped = filter_drafts(answer.candidates, steps, observations)
    result.candidates, over = to_candidates(drafts, observations)
    result.dropped += dropped + over
    result.status = "ok" if result.candidates else "no_candidate"
    return result
