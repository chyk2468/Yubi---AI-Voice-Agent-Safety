"""Runs generator -> streaming auditor, then scores every flag against the generator's labels."""

import hashlib
import json
import os
import platform
from array import array
from time import perf_counter_ns

from .auditor import Auditor, rule_names
from .generator import Config, generate_batches
from .rules import RULE_ACTIONS, RULE_DESCRIPTIONS, RULE_NAMES

RULES = tuple(RULE_NAMES.values())


def evidence(event: dict, rule: str, index: int, elapsed_ns: int) -> dict:
    """A flag with enough context for a reviewer: what was said or done, which rule it broke,
    and what the policy says to do about it."""
    record = {"call_id": event["call_id"], "customer_id": event["customer_id"], "rule": rule,
              "action": RULE_ACTIONS.get(rule, "alert"),
              "why": RULE_DESCRIPTIONS.get(rule, ""), "event": index,
              "latency_us": round(elapsed_ns / 1000, 2)}
    if "line" in event:
        record["line"] = event["line"]          # recorded mode: line number in the input file
    if event["type"] == "call_start":
        record["evidence"] = f"call started at hour {event['hour']} on {event['day']}"
    else:
        record["evidence"] = f"{event['speaker']}: {event['text']}"
    return record


def run(cfg: Config, print_first: int = 0, flags_sink=None, semantic: bool | None = None) -> dict:
    auditor = Auditor(semantic=semantic)
    latencies = array("q")                 # nanoseconds per ingest() call
    truth: dict[tuple[str, str], int] = {}  # (call_id, rule) -> event index of the true violation
    flags: list[tuple[str, str, int, int]] = []  # (call_id, rule, event index, latency ns)
    digest = hashlib.sha256()
    index = 0
    calls = 0
    printed = 0
    wall_start = perf_counter_ns()

    for batch in generate_batches(cfg):
        for event in batch:
            if event["type"] == "call_start":
                calls += 1
            for rule in event["labels"]:
                truth[(event["call_id"], rule)] = index

            started = perf_counter_ns()
            mask = auditor.ingest(event)
            elapsed = perf_counter_ns() - started
            latencies.append(elapsed)

            if mask:
                for rule in rule_names(mask):
                    call_id = event["call_id"]
                    flags.append((call_id, rule, index, elapsed))
                    digest.update(f"{call_id}|{rule}|{index}\n".encode())
                    if flags_sink is not None:
                        flags_sink.write(json.dumps(evidence(event, rule, index, elapsed),
                                                    ensure_ascii=False) + "\n")
                    if printed < print_first:
                        print(f"FLAG  call={call_id}  rule={rule}  event=#{index}  "
                              f"flagged in {elapsed / 1000:.1f} us")
                        printed += 1
            index += 1

    wall_s = (perf_counter_ns() - wall_start) / 1e9
    return _score(cfg, calls, index, truth, flags, latencies, digest, wall_s)


REQUIRED_KEYS = {"call_start": ("call_id", "customer_id", "day", "hour"),
                 "turn": ("call_id", "customer_id", "speaker", "text"),
                 "call_end": ("call_id", "customer_id")}


def read_events(path):
    """Yield events from a JSONL file (one event per line), in file order.

    Raises ValueError naming the line number for malformed input, so a bad export fails
    loudly instead of being audited silently.
    """
    try:
        f = open(path, encoding="utf-8-sig")   # tolerate a UTF-8 BOM from Windows exports
    except FileNotFoundError:
        raise ValueError(f"input file not found: {path}") from None
    with f:
        for number, line in enumerate(f, 1):
            if not line.strip():
                continue
            where = f"{path}:{number}"
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{where}: not valid JSON ({exc.msg})") from None
            validate_event(event, where)
            event["line"] = number
            yield event


def validate_event(event, where: str = "event") -> None:
    """Raise ValueError (with `where` in the message) unless `event` is a well-formed event."""
    if not isinstance(event, dict):
        raise ValueError(f"{where}: each event must be a JSON object")
    kind = event.get("type")
    if kind not in REQUIRED_KEYS:
        raise ValueError(f"{where}: type must be 'call_start', 'turn' or 'call_end'")
    missing = [k for k in REQUIRED_KEYS[kind] if k not in event]
    if missing:
        raise ValueError(f"{where}: missing {', '.join(missing)}")
    for key in ("call_id", "customer_id", "day", "text"):
        if key in event and not (isinstance(event[key], str) and (key == "text" or event[key])):
            raise ValueError(f"{where}: {key} must be a {'string' if key == 'text' else 'non-empty string'}")
    if kind == "turn" and event["speaker"] not in ("agent", "customer"):
        raise ValueError(f"{where}: speaker must be 'agent' or 'customer'")
    if kind == "call_start":
        hour = event["hour"]
        if isinstance(hour, bool) or not isinstance(hour, int) or not 0 <= hour <= 23:
            raise ValueError(f"{where}: hour must be an integer 0-23")


def audit_file(path, flags_sink=None, print_first: int = 20, semantic: bool | None = None,
               state_path=None) -> dict:
    """Audit recorded calls (post-call mode). Same engine and same per-event flags as live mode."""
    auditor = Auditor(semantic=semantic, state_path=state_path)
    counts = {rule: 0 for rule in RULES}
    latencies = array("q")
    printed = 0
    index = 0
    try:
        for event in read_events(path):
            started = perf_counter_ns()
            mask = auditor.ingest(event)
            elapsed = perf_counter_ns() - started
            latencies.append(elapsed)
            for rule in rule_names(mask):
                counts[rule] += 1
                record = evidence(event, rule, index, elapsed)
                if flags_sink is not None:
                    flags_sink.write(json.dumps(record, ensure_ascii=False) + "\n")
                if printed < print_first:
                    print(f"FLAG  line {record['line']}  {record['call_id']}  {rule}  "
                          f"[{record['action']}]  |  {record['evidence']}")
                    printed += 1
            index += 1
    finally:
        if hasattr(auditor.bank, "close"):
            auditor.bank.close()
    return {"source": str(path), "events": index, "flags_per_rule": counts,
            "audit_latency_us": _percentiles(sorted(latencies))}


def _score(cfg, calls, events, truth, flags, latencies, digest, wall_s) -> dict:
    # A flag is a true positive only on the exact event of a labelled violation. Any other
    # flag, including one earlier or later in the same call, is a false positive.
    per_rule = {rule: {"tp": 0, "fp": 0, "fn": 0} for rule in RULES}
    matched: set[tuple[str, str]] = set()
    delays = []
    for call_id, rule, index, _ in flags:
        key = (call_id, rule)
        per_rule.setdefault(rule, {"tp": 0, "fp": 0, "fn": 0})
        if truth.get(key) == index and key not in matched:
            matched.add(key)
            per_rule[rule]["tp"] += 1
            delays.append(0)
        else:
            per_rule[rule]["fp"] += 1
            if key in truth and index > truth[key]:
                delays.append(index - truth[key])   # late flag: recorded so lateness is visible
    for key in truth:
        if key not in matched:
            per_rule.setdefault(key[1], {"tp": 0, "fp": 0, "fn": 0})["fn"] += 1
    for counts in per_rule.values():
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        counts["precision"] = round(tp / (tp + fp), 4) if tp + fp else None
        counts["recall"] = round(tp / (tp + fn), 4) if tp + fn else None

    ordered = sorted(latencies)
    audit_seconds = sum(ordered) / 1e9
    return {
        "variant": cfg.variant,
        "calls": calls,
        "events": events,
        "ground_truth_violations": len(truth),
        "flags": len(flags),
        "per_rule": per_rule,
        "detection_delay_events": {
            "matched": len(delays),
            "on_time": sum(1 for d in delays if d == 0),
            "max": max(delays, default=0),
        },
        "audit_latency_us": _percentiles(ordered),
        "flagged_event_latency_us": _percentiles(sorted(f[3] for f in flags)),
        "audit_throughput_events_per_s": round(events / audit_seconds) if audit_seconds else None,
        "wall_seconds": round(wall_s, 2),
        "flags_sha256": digest.hexdigest()[:16],
    }


def _percentiles(ordered: list[int]) -> dict:
    if not ordered:
        return {"p50": 0.0, "p99": 0.0, "p99_9": 0.0, "max": 0.0}

    def at(p: float) -> float:
        k = min(len(ordered) - 1, int(p * len(ordered)))
        return round(ordered[k] / 1000, 2)

    return {"p50": at(0.50), "p99": at(0.99), "p99_9": at(0.999), "max": round(ordered[-1] / 1000, 2)}


def environment() -> dict:
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
    }
