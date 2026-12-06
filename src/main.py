"""One-command entry point:  python -m src.main

Generates synthetic calls, audits them as one stream, scores every flag against the
ground-truth labels, and writes out/report.json and out/flags.jsonl.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _non_negative_int(text: str) -> int:
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be zero or more")
    return value


def main(argv=None) -> int:
    # Never crash on a console that cannot show non-ASCII text (e.g. Windows cp1252): escape instead.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Streaming safety audit of synthetic voice-agent calls.")
    parser.add_argument("--calls", type=_positive_int, default=100_000, help="in-distribution calls to audit")
    parser.add_argument("--heldout-calls", type=_positive_int, default=20_000,
                        help="calls in each paraphrase set (dev and fresh test)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--print-flags", type=_non_negative_int, default=8, help="flags to print live")
    parser.add_argument("--input", type=Path, help="audit recorded calls from a JSONL file instead of the benchmark")
    parser.add_argument("--state", type=Path,
                        help="SQLite file that keeps opt-outs and call counts across runs (recorded mode)")
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except (OSError, ValueError, sqlite3.Error) as exc:   # bad policy, bad input, unwritable output or state
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _run(args) -> int:
    # Imported here so that a broken policy file is reported as a clean error, not a traceback.
    from . import dashboard
    from .generator import Config
    from .pipeline import audit_file, environment, run

    args.out.mkdir(parents=True, exist_ok=True)
    if args.input is not None:
        with open(args.out / "recorded_flags.jsonl", "w", encoding="utf-8") as sink:
            result = audit_file(args.input, flags_sink=sink, print_first=args.print_flags, state_path=args.state)
        (args.out / "recorded_report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"\naudited {result['events']} events from {args.input}")
        for rule, n in result["flags_per_rule"].items():
            print(f"  {rule:<16}{n:>6}")
        print(f"flags with evidence: {args.out / 'recorded_flags.jsonl'}")
        dashboard.write(args.out / "dashboard.html", None, args.out / "recorded_flags.jsonl",
                        f"Recorded-call audit: {args.input.name}")
        print(f"dashboard: {args.out / 'dashboard.html'}")
        return 0

    with open(args.out / "flags.jsonl", "w", encoding="utf-8") as sink:
        in_distribution = run(Config(calls=args.calls, seed=args.seed, variant="train"),
                              print_first=args.print_flags, flags_sink=sink)
    heldout = run(Config(calls=args.heldout_calls, seed=args.seed + 1, variant="heldout"), semantic=False)
    fresh_cfg = Config(calls=args.heldout_calls, seed=args.seed + 2, variant="fresh")
    fresh_regex = run(fresh_cfg, semantic=False)
    fresh_semantic = run(fresh_cfg, semantic=True)
    final = run(Config(calls=args.heldout_calls, seed=args.seed + 3, variant="final"), semantic=False)

    report = {"environment": environment(), "in_distribution": in_distribution,
              "heldout_dev_regex_only": heldout,
              "fresh_test_regex_only": fresh_regex, "fresh_test_with_semantic": fresh_semantic,
              "final_test_regex_only": final}
    (args.out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    dashboard.write(args.out / "dashboard.html", report, args.out / "flags.jsonl",
                    "Voice-agent safety audit: benchmark")
    _print_summary(report)
    print(f"\ndashboard: {args.out / 'dashboard.html'}")
    return 0


SECTIONS = ("in_distribution", "heldout_dev_regex_only", "fresh_test_regex_only", "fresh_test_with_semantic",
            "final_test_regex_only")


def _print_summary(report: dict) -> None:
    for name in SECTIONS:
        r = report[name]
        print(f"\n== {name}: {r['calls']} calls, {r['events']} events, "
              f"{r['ground_truth_violations']} labelled violations ==")
        print(f"{'rule':<16}{'TP':>7}{'FP':>7}{'FN':>7}{'precision':>11}{'recall':>9}")
        for rule, c in r["per_rule"].items():
            precision = "n/a" if c["precision"] is None else f"{c['precision']:.4f}"
            recall = "n/a" if c["recall"] is None else f"{c['recall']:.4f}"
            print(f"{rule:<16}{c['tp']:>7}{c['fp']:>7}{c['fn']:>7}{precision:>11}{recall:>9}")
        lat = r["audit_latency_us"]
        print(f"per-event audit latency (us): p50={lat['p50']} p99={lat['p99']} "
              f"p99.9={lat['p99_9']} max={lat['max']}")
        print(f"throughput: {r['audit_throughput_events_per_s']} events/s   "
              f"wall: {r['wall_seconds']} s   flags sha256: {r['flags_sha256']}")


if __name__ == "__main__":
    raise SystemExit(main())
