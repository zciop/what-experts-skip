"""A complete made-up test. It proves that the parts fit together and measures nothing."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import httpx2

from app.config import Settings
from app.ffmpeg import find_ffmpeg
from app.nebius import NebiusClient
from evals.bench.data import REQUIRED, Annotation, Bench, Item, Manifest, Source
from evals.bench.run import BenchRun, fingerprint, run_cases
from evals.bench.score import Judgement

DATASETS = ("MOCK-1", "MOCK-2")


def make_bench(home: Path, ffmpeg: str = "") -> Bench:
    bench = Bench(home)
    kinds = [kind for kind, count in REQUIRED.items() for _ in range(count)]
    sources = [
        Source(dataset=d, url="", license="made up", external_inference_ok=True) for d in DATASETS
    ]
    manifest, notes = Manifest(sources=sources), {}
    first: Path | None = None
    for number, kind in enumerate(kinds, 1):
        case_id = f"MOCK-{number:03}"
        item = Item(
            case_id=case_id,
            set="A",
            dataset=DATASETS[number % 2],
            recording_id=str(number),
            camera="",
            kind=kind,
            start_s=0,
            end_s=6,
        )
        manifest.items.append(item)
        answer = {
            "deleted": 1,
            "answer_action": "[MOCK] press the lid",
            "answer_start_s": 2,
            "answer_end_s": 4,
        }
        notes[case_id] = Annotation(
            case_id=case_id,
            steps=["[MOCK] open the box", "[MOCK] press the lid", "[MOCK] close the box"],
            confirmed=True,
            **(answer if kind == "deleted" else {}),
        )
        clip = bench.clip(item)
        clip.parent.mkdir(parents=True, exist_ok=True)
        if first is None:
            command = [find_ffmpeg(ffmpeg), "-v", "error", "-nostdin", "-y", "-f", "lavfi"]
            command += ["-i", "testsrc=size=160x120:rate=5:duration=6", "-pix_fmt", "yuv420p"]
            subprocess.run([*command, str(clip)], check=True, timeout=60)
            first = clip
        else:
            shutil.copyfile(first, clip)
    bench.save_manifest(manifest)
    bench.save_annotations(notes)
    return bench


def answer(request: httpx2.Request) -> httpx2.Response:
    """Ask about the lid when the manual does not mention it."""
    texts = " ".join(re.findall(r'"text": "((?:[^"\\]|\\.)*)"', request.content.decode()))
    missing = "press the lid" not in texts.split("Manual:")[-1].split("manual")[-1]
    seen = {"start_s": 2, "end_s": 3, "object": "[MOCK] lid", "action": "press"}
    draft = {
        "step_id": "s1",
        "observation": 0,
        "object": "[MOCK] lid",
        "action": "press",
        "relation": "missing" if missing else "already_written",
        "impact": "high",
        "certainty": "high",
        "question": "[MOCK] What happens if the lid is not pressed?",
    }
    body = {
        "observations": [seen | {"visibility": "visible"}],
        "candidates": [draft],
        "checks": [{"group": 0, "shown": "yes"}],
    }
    choice = {"finish_reason": "stop", "message": {"content": json.dumps(body)}}
    return httpx2.Response(200, json={"mock": True, "choices": [choice]})


def judge_all(run: BenchRun) -> None:
    for question in run.questions():
        deleted = run.data["cases"][question["case_id"]]["kind"] == "deleted"
        grounded = True if deleted and question["time"] else None
        judgement = Judgement(hit=deleted or None, needless=0 if deleted else 1, grounded=grounded)
        run.judgements[question["item_id"]] = judgement
    for item_id, judgement in list(run.judgements.items())[-1:]:
        run.judge(item_id, judgement)


def run_mock(settings: Settings, folder: Path) -> BenchRun:
    shutil.rmtree(folder, ignore_errors=True)
    bench = make_bench(folder / "data", settings.ffmpeg_path)
    cases, problems = bench.ready("A")
    if problems:
        raise RuntimeError("; ".join(problems))
    client = NebiusClient(settings, httpx2.MockTransport(answer))
    header = {
        "mock": True,
        "model": settings.nebius_model,
        "media": "video",
        "set": "A",
        "fingerprint": fingerprint(settings, "video", cases),
    }
    try:
        run = BenchRun.open(folder, header, cases)
        run_cases(client, bench, run, cases)
    finally:
        client.close()
    judge_all(run)
    return run
