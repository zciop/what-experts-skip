import argparse
import sys
from pathlib import Path

import uvicorn
from pydantic import ValidationError

from app.config import REPO_ROOT, Settings
from evals.pilot.review import create_app
from evals.pilot.run import RESULTS, load_run, run_pilot
from evals.pilot.verdict import NOT_MEASURED, decide


def interval(value: str) -> float:
    number = float(value)
    if not 0.1 <= number <= 10:
        raise argparse.ArgumentTypeError("must be between 0.1 and 10")
    return number


def print_report(folder: Path) -> None:
    run, judgements = load_run(folder)
    if run["mock"]:
        print(f"MOCK RUN: {run['mock_reason']}. Nothing was sent to the model.")
    row = "{:<18} {:<15} {:<7} {:<13} {:<14} {:<12} {}"
    print(row.format("case", "status", "input", "observations", "time match*", "cost USD", "human"))
    for case in run["cases"]:
        seen = case["observations"]
        overlap = {None: "-", True: "yes", False: "no"}[case["time_overlap"]]
        cost = NOT_MEASURED if case["cost_usd"] is None else f"{case['cost_usd']:.5f}"
        human = NOT_MEASURED if run["mock"] else judgements.get(case["id"], "not judged")
        values = (case["input_used"] or "-", "-" if seen is None else len(seen), overlap)
        print(row.format(case["id"], case["status"], *values, cost, human))
        if case["error"]:
            print(f"  {case['error']}")
    print("* Reference only: some visible observation overlaps the expected time.")
    print(f"Decision: {decide(run, judgements)['decision']}")
    print(f"Results:  {folder}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m evals.pilot")
    commands = parser.add_subparsers(dest="command")
    parser.add_argument("--cases", type=Path, default=REPO_ROOT / "data/pilot/cases.json")
    parser.add_argument("--input", choices=("auto", "video", "frames"), default="auto")
    parser.add_argument("--frame-interval", type=interval, default=1.0, metavar="SECONDS")
    parser.add_argument("--mock", action="store_true", help="never call the model")
    review = commands.add_parser("review", help="judge the results next to the videos")
    review.add_argument("--run", type=Path, help="result folder; the newest one by default")
    review.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()

    if args.command == "review":
        runs = sorted(p.parent for p in RESULTS.glob("*/result.json"))
        folder = args.run or (runs[-1] if runs else None)
        if folder is None or not (folder / "result.json").is_file():
            print("No results found. Run python -m evals.pilot first.", file=sys.stderr)
            return 1
        print(f"Open http://localhost:{args.port} (Ctrl+C to stop)\nReviewing {folder}")
        uvicorn.run(create_app(folder), host="127.0.0.1", port=args.port, log_level="warning")
        print_report(folder)
        return 0

    try:
        folder = run_pilot(Settings(), args.cases, args.input, args.frame_interval, args.mock)
    except (RuntimeError, ValidationError, ValueError, OSError) as error:
        print(f"Stopped before any video was sent: {error}", file=sys.stderr)
        print(f"Decision: {NOT_MEASURED}")
        return 1
    print_report(folder)
    print("Next: judge the answers with")
    print("  uv run --project evals python -m evals.pilot review")
    return 0


if __name__ == "__main__":
    sys.exit(main())
