"""Made-up videos and answers. They only prove that the parts are connected."""

import json
import subprocess
from pathlib import Path

import httpx2

from app.ffmpeg import find_ffmpeg
from evals.pilot.cases import CASE_IDS, Case


def make_cases(folder: Path, ffmpeg: str) -> list[tuple[Case, Path]]:
    folder.mkdir(parents=True, exist_ok=True)
    cases = []
    for case_id in CASE_IDS:
        video = folder / f"{case_id}.mp4"
        source = "testsrc=size=320x240:rate=10:duration=6"
        command = [find_ffmpeg(ffmpeg), "-v", "error", "-nostdin", "-y", "-f", "lavfi"]
        command += ["-i", source, "-pix_fmt", "yuv420p", str(video)]
        subprocess.run(command, check=True, timeout=60)
        case = Case(
            id=case_id,
            video=video.name,
            manual="[MOCK] Manual text.",
            expected_action="[MOCK] Expected action.",
            expected_start_s=2,
            expected_end_s=4,
        )
        cases.append((case, video))
    return cases


def transport(model: str) -> httpx2.MockTransport:
    observation = {
        "start_s": 2.0,
        "end_s": 3.0,
        "object": "[MOCK] object",
        "action": "[MOCK] This is not a model answer.",
        "before": "[MOCK]",
        "after": "[MOCK]",
        "visibility": "visible",
    }

    def handle(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": model}]})
        text = json.dumps({"observations": [observation]})
        # No token counts: a mock run has none, and none are invented.
        choice = {"finish_reason": "stop", "message": {"role": "assistant", "content": text}}
        return httpx2.Response(200, json={"mock": True, "choices": [choice]})

    return httpx2.MockTransport(handle)
