"""Run the three methods once on the pilot videos. Usage: python -m evals.compare"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx2

from app.config import REPO_ROOT, Settings
from app.engine.independent import run_independent
from app.engine.models import EngineResult
from app.engine.single import run_single
from app.engine.text_only import run_text_only
from app.media import MediaKind, frame_parts, video_parts
from app.nebius import NebiusClient
from app.video import inspect
from evals.pilot.cases import Case
from evals.pilot.mock import make_cases
from evals.pilot.run import save_json, why_mock
from evals.pilot.verdict import NOT_MEASURED

RESULTS = Path(__file__).resolve().parent / "results" / "compare"


def mock_answer(request: httpx2.Request) -> httpx2.Response:
    """One made-up answer that has the fields of all four request types."""
    action = "[MOCK] This is not a model answer."
    seen = {"start_s": 2, "end_s": 3, "object": "[MOCK]", "action": action, "visibility": "visible"}
    draft = {
        "step_id": "s1",
        "observation": 0,
        "object": "[MOCK]",
        "action": action,
        "relation": "missing",
        "impact": "high",
        "certainty": "high",
        "question": "[MOCK] What happens if this is skipped?",
    }
    answer = {
        "observations": [seen],
        "candidates": [draft],
        "checks": [{"group": 0, "shown": "yes"}],
    }
    choice = {"finish_reason": "stop", "message": {"content": json.dumps(answer)}}
    return httpx2.Response(200, json={"mock": True, "choices": [choice]})


def compare_case(
    client: NebiusClient, case: Case, video: Path, media_kind: MediaKind
) -> list[EngineResult]:
    duration_s = inspect(video, client.settings.ffmpeg_path).duration_s
    if media_kind == "video":
        media = video_parts(video)
    else:
        with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            media = frame_parts(video, Path(folder), ffmpeg=client.settings.ffmpeg_path)
    return [
        run_text_only(client, case.manual),
        run_single(client, media, duration_s, case.manual),
        run_independent(client, video, media, duration_s, case.manual),
    ]


def run_compare(
    settings: Settings,
    cases_file: Path,
    media_kind: MediaKind = "video",
    force_mock: bool = False,
    results: Path = RESULTS,
) -> Path:
    reason, cases = ("--mock was given", []) if force_mock else why_mock(settings, cases_file)
    client = NebiusClient(settings, httpx2.MockTransport(mock_answer) if reason else None)
    try:
        problem = None if client.mock else client.model_problem()
        if problem:
            raise RuntimeError(problem)
        now = datetime.now(UTC)
        folder = results / (now.strftime("%Y%m%dT%H%M%S%fZ") + ("-MOCK" if reason else ""))
        folder.mkdir(parents=True)
        if reason:
            cases = make_cases(folder / "videos", settings.ffmpeg_path)
        run = {"mock": client.mock, "mock_reason": reason, "media": media_kind, "results": []}
        for case, video in cases:
            for result in compare_case(client, case, video, media_kind):
                row = {"case_id": case.id, "cost_usd": result.cost_usd, **result.model_dump()}
                run["results"].append(row)
            # Save after each case so a later crash does not lose a paid answer.
            save_json(folder / "result.json", run)
        return folder
    finally:
        client.close()


def print_report(folder: Path) -> None:
    run = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    if run["mock"]:
        print(f"MOCK RUN: {run['mock_reason']}. Nothing was sent to the model.")
    row = "{:<18} {:<10} {:<18} {:<11} {:<6} {}"
    print(row.format("case", "method", "status", "candidates", "calls", "cost USD"))
    for r in run["results"]:
        cost = NOT_MEASURED if r["cost_usd"] is None else f"{r['cost_usd']:.5f}"
        counts = len(r["candidates"]), len(r["calls"])
        print(row.format(r["case_id"], r["method"], r["status"], *counts, cost))
        for c in r["candidates"]:
            print(f"  {c['rank']}. {c['question']}")
    print("Detection results: " + NOT_MEASURED + " (nobody has scored these answers)")
    print(f"Results: {folder}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m evals.compare")
    parser.add_argument("--cases", type=Path, default=REPO_ROOT / "data/pilot/cases.json")
    parser.add_argument("--media", choices=("video", "frames"), default="video")
    parser.add_argument("--mock", action="store_true", help="never call the model")
    args = parser.parse_args()
    try:
        folder = run_compare(Settings(), args.cases, args.media, args.mock)
    except (RuntimeError, ValueError, OSError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    print_report(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
