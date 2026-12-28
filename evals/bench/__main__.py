import argparse
import json
import sys
from pathlib import Path

import uvicorn

from app.config import Settings
from app.nebius import NebiusClient
from evals.bench import cc4d
from evals.bench.clip import cut_all
from evals.bench.data import Bench, DataError
from evals.bench.mock import run_mock
from evals.bench.run import (
    BenchRun,
    fingerprint,
    highest_cost,
    measured_cost,
    run_cases,
    run_folder,
)
from evals.bench.score import METHODS, is_futile
from evals.bench.web import annotate_app, judge_app
from evals.compare import RESULTS as COMPARE_RESULTS
from evals.pilot.verdict import NOT_MEASURED

COLUMNS = (
    ("action hits", "action_hits"),
    ("with evidence", "grounded_hits"),
    ("needless, normal", "needless_normal"),
    ("needless, deleted", "needless_deleted"),
    ("nothing visible", "nothing_visible"),
    ("failed", "failed"),
    ("not judged", "unjudged"),
)


def print_report(run: BenchRun) -> None:
    if run.data["mock"]:
        print("MOCK RUN. These counts come from made-up answers and measure nothing.")
    datasets = sorted({c["dataset"] for c in run.data["cases"].values()})
    for name in [*datasets, None]:
        cases = [c for c in run.data["cases"].values() if name in (None, c["dataset"])]
        kinds = [sum(c["kind"] == k for c in cases) for k in ("deleted", "normal")]
        print(f"\n{name or 'All'}: {kinds[0]} deletion cases, {kinds[1]} normal cases")
        print(f"  {'':<20}" + "".join(f"{m:>11}" for m in METHODS))
        tallies = run.tallies(name)
        for label, field in COLUMNS:
            values = [str(getattr(tallies[m], field)) for m in METHODS]
            if field == "grounded_hits":
                values[0] = "-"
            print(f"  {label:<20}" + "".join(f"{v:>11}" for v in values))
        share = []
        for m in METHODS:
            t = tallies[m]
            share.append(f"{t.action_hits}/{t.questions_deleted}" if t.questions_deleted else "-")
        print(f"  {'hits per question':<20}" + "".join(f"{v:>11}" for v in share))
        cost, calls, wait = [], [], []
        for m in METHODS:
            results = [c["results"][m] for c in cases if m in c["results"]]
            tries = [t for r in results for t in [r, *r["earlier_tries"]]]
            known = [t["cost_usd"] for t in tries]
            all_calls = [c for t in tries for c in t["calls"]]
            cost.append(f"{sum(known):.4f}" if known and None not in known else NOT_MEASURED)
            calls.append(str(len(all_calls)))
            seconds = [c["latency_ms"] / 1000 for c in all_calls if c["latency_ms"] is not None]
            mock_or_empty = run.data["mock"] or not results
            wait.append(NOT_MEASURED if mock_or_empty else f"{sum(seconds) / len(results):.1f}")
        for label, values in (("calls", calls), ("cost USD", cost), ("seconds per case", wait)):
            print(f"  {label:<20}" + "".join(f"{v:>11}" for v in values))
    decision, reason = run.decision()
    print(f"\nDecision: {decision} ({reason})")
    print(f"Results:  {run.folder}")


def start(settings: Settings, bench: Bench, args: argparse.Namespace) -> None:
    if args.set == "B":
        first = run_folder("A") / "run.json"
        if not first.is_file() or BenchRun(first.parent).decision()[0] != "retest_once":
            raise DataError("set B is only for the second test, after set A gave retest_once")
    cases, problems = bench.ready(args.set)
    if problems:
        raise DataError("not ready:\n  - " + "\n  - ".join(problems))
    highest = highest_cost(settings, len(cases))
    measured = measured_cost(COMPARE_RESULTS, len(cases))
    guess = NOT_MEASURED if measured is None else f"${measured:.2f}"
    print(f"Expected cost from the last real comparison: {guess}")
    print(f"Highest possible cost: ${highest:.2f}. Spending limit: ${settings.cost_limit_usd:.2f}")
    if not args.approve_cost:
        print("Nothing was sent. Add --approve-cost to start.")
        return
    if not settings.has_api_key:
        raise DataError("NEBIUS_API_KEY is not set")
    header = {
        "mock": False,
        "model": settings.nebius_model,
        "media": args.media,
        "set": args.set,
        "fingerprint": fingerprint(settings, args.media, cases),
    }
    run = BenchRun.open(run_folder(args.set), header, cases)
    if is_futile(run.tallies()):
        print("Stopped: neither video method can reach 28 of 40 any more.")
        return
    client = NebiusClient(settings)
    try:
        problem = client.model_problem()
        if problem:
            raise DataError(problem)
        done = run_cases(client, bench, run, cases, args.batch)
    finally:
        client.close()
    print(f"Worked on {done} cases. Judge them, then run this again for the next ones.")


def serve(app, port: int) -> None:
    print(f"Open http://localhost:{port} (Ctrl+C to stop)")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m evals.bench")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("mock", help="run the whole test with made-up data")
    select = commands.add_parser("select-cc4d", help="choose clips and write drafts")
    select.add_argument("annotations", type=Path, help="complete_step_annotations.json")
    select.add_argument("--deleted", type=int, default=40)
    select.add_argument("--normal", type=int, default=20)
    select.add_argument("--dev", type=int, default=3)
    select.add_argument("--seed", type=int, default=1)
    cut = commands.add_parser("cut", help="cut the clips from the original videos")
    cut.add_argument("originals", type=Path, help="folder with one folder per dataset")
    commands.add_parser("check", help="show what is still missing")
    annotate = commands.add_parser("annotate", help="confirm the answers")
    annotate.add_argument("--port", type=int, default=8011)
    start_run = commands.add_parser("run", help="show the cost, or start the test")
    judge = commands.add_parser("judge", help="judge the questions")
    judge.add_argument("--port", type=int, default=8012)
    report = commands.add_parser("report", help="show the counts and the decision")
    for command in (start_run, judge, report):
        command.add_argument("--set", choices=("A", "B"), default="A")
    for command in (judge, report):
        command.add_argument("--mock", action="store_true")
    start_run.add_argument("--media", choices=("video", "frames"), default="video")
    start_run.add_argument("--batch", type=int, default=20, help="cases per start")
    start_run.add_argument("--approve-cost", action="store_true")
    args = parser.parse_args()

    settings, bench = Settings(), Bench()
    try:
        if args.command == "mock":
            print_report(run_mock(settings, run_folder("A", mock=True)))
        elif args.command == "select-cc4d":
            if (bench.home / "manifest.json").exists():
                raise DataError(f"{bench.home / 'manifest.json'} exists and is not overwritten")
            counts = args.deleted, args.normal, args.dev, args.seed
            manifest, drafts = cc4d.select(args.annotations, *counts)
            bench.save_manifest(manifest)
            bench.save_annotations({d.case_id: d for d in drafts})
            print(f"{len(drafts)} drafts written. A person has to confirm each one.")
        elif args.command == "cut":
            made, missing = cut_all(bench, args.originals, settings.ffmpeg_path)
            print(f"{made} clips made.")
            if missing:
                print("Original video not found: " + ", ".join(missing))
        elif args.command == "check":
            cases, problems = bench.ready("A")
            print(f"Set A: {len(cases)} confirmed cases")
            print("\n".join(f"  - {p}" for p in problems) or "  ready")
        elif args.command == "annotate":
            serve(annotate_app(bench), args.port)
        elif args.command == "run":
            start(settings, bench, args)
        else:
            folder = run_folder(args.set, args.mock)
            if not (folder / "run.json").is_file():
                raise DataError(f"{NOT_MEASURED}: no results in {folder}")
            if args.command == "judge":
                home = Bench(folder / "data") if args.mock else bench
                serve(judge_app(home, folder), args.port)
            print_report(BenchRun(folder))
    except (DataError, ValueError, OSError, json.JSONDecodeError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
