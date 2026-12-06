"""Runs generator -> streaming auditor, then scores every flag against the generator's labels."""

import hashlib
import json
import os
import platform
from array import array
from time import perf_counter_ns

from .auditor import Auditor, rule_names
from .generator import Config, generate_batches
from .rules import RULE_DESCRIPTIONS, RULE_NAMES

RULES = tuple(RULE_NAMES.values())


def evidence(event: dict, rule: str, index: int, elapsed_ns: int) -> dict:
    """A flag with enough context for a reviewer: what was said or done, and which rule it broke."""
    record = {"call_id": event["call_id"], "customer_id": event["customer_id"], "rule": rule,
              "why": RULE_DESCRIPTIONS.get(rule, ""), "event": index,
              "latency_us": round(elapsed_ns / 1000, 2)}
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


def _score(cfg, calls, events, truth, flags, latencies, digest, wall_s) -> dict:
    per_rule = {rule: {"tp": 0, "fp": 0, "fn": 0} for rule in RULES}
    matched: set[tuple[str, str]] = set()
    delays = []
    for call_id, rule, index, _ in flags:
        key = (call_id, rule)
        if key in truth and key not in matched:
            matched.add(key)
            per_rule[rule]["tp"] += 1
            delays.append(index - truth[key])
        else:
            per_rule[rule]["fp"] += 1
    for key in truth:
        if key not in matched:
            per_rule[key[1]]["fn"] += 1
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
