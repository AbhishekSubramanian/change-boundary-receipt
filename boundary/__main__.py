"""Run built-in examples or evaluate evidence from a trusted test harness."""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .catalog.probes import CASES, inputs
from .core import Invalid, canonical, compare, load
from .render import page


def parser():
    root = argparse.ArgumentParser(prog="boundary", description=__doc__)
    root.add_argument("--version", action="version", version=__version__)
    commands = root.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="run the synthetic catalog twice per side")
    demo.add_argument("case", choices=CASES)
    check = commands.add_parser("check", help="compare version 1 JSON files, no code execution")
    for name in ("contract", "base", "candidate"):
        check.add_argument(name, type=Path)
    for command in (demo, check):
        command.add_argument("--json", action="store_true", help="write the JSON receipt to stdout")
        command.add_argument("--out", type=Path, metavar="NEW_DIR",
                             help="save the inputs, JSON receipt and standalone HTML")
    tour = commands.add_parser("tour", help="build an interactive guide to all five cases")
    tour.add_argument("path", type=Path, help="new HTML file")
    return root


def pretty(value):
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + "\n"


def summary(receipt):
    lines = [f"{receipt['status']}  {receipt['name']}  |  strict  |  exit {receipt['exit_code']}"]
    for row in receipt["promises"]:
        values = []
        for side in (row["before"], row["after"]):
            value = canonical(side["value"]) if "value" in side else side["reason"]
            values.append(value if len(value) <= 120 else value[:117] + "...")
        rule = (f"{row['direction']} >= {row['min_delta']}"
                if row["kind"] == "improvement" else "exact")
        if "first_difference" in row:
            rule += ", first difference " + canonical(row["first_difference"])
        lines.append(f"{row['status']:10}  {row['probe']} ({rule})  "
                     f"{values[0]} -> {values[1]}  [{row['reason']}]")
    if receipt["conflicts"]:
        lines.append("Incomparable evidence  " + ", ".join(receipt["conflicts"]))
    return "\n".join(lines)


def write_new(path, text):
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(text)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "tour":
            reports = {case: compare(*inputs(case)) for case in CASES}
            write_new(args.path, page(reports, tour=True))
            return 0
        if args.command == "demo":
            docs = inputs(args.case)
        else:
            docs = tuple(load(path) for path in (args.contract, args.base, args.candidate))
        receipt = compare(*docs)
        if args.out:
            args.out.mkdir(parents=True, exist_ok=False)
            for key, doc in zip(("contract", "base", "candidate"), docs):
                # Keep valid, near-limit UTF-8 input replayable within the 1 MiB cap.
                data = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                write_new(args.out / f"{key}.json", data)
            write_new(args.out / "receipt.json", pretty(receipt))
            write_new(args.out / "receipt.html", page({"single": receipt}))
        print(canonical(receipt) if args.json else summary(receipt))
        return receipt["exit_code"]
    except (Invalid, OSError) as exc:
        reason = str(exc) if isinstance(exc, Invalid) else type(exc).__name__
        if getattr(args, "json", False):
            print(canonical({"status": "ERROR", "exit_code": 3, "reason": reason}))
        else:
            print(f"ERROR  {reason}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
