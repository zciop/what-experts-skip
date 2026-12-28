import json

import httpx2

from app.config import Settings
from app.nebius import NebiusClient


def reply(answer, prompt_tokens=50_000, finish="stop"):
    text = answer if isinstance(answer, str) else json.dumps(answer)
    choice = {"finish_reason": finish, "message": {"content": text}}
    usage = {"prompt_tokens": prompt_tokens, "completion_tokens": 100}
    return httpx2.Response(200, json={"choices": [choice], "usage": usage})


class Script:
    """Gives the prepared answers in order and remembers every request body."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.bodies = []

    def __call__(self, request):
        self.bodies.append(request.content.decode())
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx2.Response) else reply(answer)


def make_client(tmp_path, script):
    settings = Settings(_env_file=None, database_path=tmp_path / "calls.sqlite3")
    return NebiusClient(settings, httpx2.MockTransport(script))


def seen(action="tucks the flap end inside", start=2.0, end=3.0, visibility="visible"):
    return {
        "start_s": start,
        "end_s": end,
        "object": "flap",
        "action": action,
        "before": "loose",
        "after": "held",
        "visibility": visibility,
    }


def draft(action="tuck the flap end inside", observation=0, **changes):
    return {
        "step_id": "s1",
        "observation": observation,
        "object": "flap",
        "action": action,
        "relation": "missing",
        "impact": "high",
        "certainty": "high",
        "question": "What happens if the flap end is not tucked in?",
    } | changes
