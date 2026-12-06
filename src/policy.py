"""Policy-as-code: every threshold, tag pattern and phrase rule lives in policies.json.

Set AUDIT_POLICY to another JSON file to run with a different policy. The stateful rules
(opt-out, hours, frequency, disclosure) keep their logic in monitors.py and only take
thresholds and patterns from here. Phrase rules ("the agent must never say X") are fully
declarative: adding one to the JSON adds a new rule, with no code change.
"""

import json
import os
import re
from pathlib import Path

DEFAULT_PATH = Path(__file__).with_name("policies.json")
MAX_PHRASE_RULES = 24  # rule bits 6..29 are reserved for phrase rules
CORE_RULES = ("OPT_OUT", "CALL_HOURS", "FREQ_CAP", "AI_DISCLOSURE", "NO_GUARANTEE", "NO_SENSITIVE_ID")


def load(path) -> dict:
    with open(path, encoding="utf-8") as f:
        policy = json.load(f)
    _validate(policy, str(path))
    return policy


def _validate(policy: dict, source: str) -> None:
    def need(cond, message):
        if not cond:
            raise ValueError(f"invalid policy {source}: {message}")

    hours = policy.get("calling_hours", {})
    need(0 <= hours.get("start", -1) <= hours.get("end", -1) <= 23, "calling_hours needs 0 <= start <= end <= 23")
    need(isinstance(policy.get("max_calls_per_day"), int) and policy["max_calls_per_day"] >= 1,
         "max_calls_per_day must be a positive integer")
    tags = policy.get("tags", {})
    for group, names in (("agent", ("SALES", "GUARANTEE", "HUMAN_CLAIM")), ("customer", ("OPTOUT", "BOT_QUESTION"))):
        for name in names:
            need(tags.get(group, {}).get(name), f"tags.{group}.{name} needs at least one pattern")
    need(tags.get("sensitive"), "tags.sensitive needs at least one pattern")
    rules = policy.get("phrase_rules", [])
    need(len(rules) <= MAX_PHRASE_RULES, f"at most {MAX_PHRASE_RULES} phrase rules")
    seen = set(CORE_RULES)
    for rule in rules:
        name = rule.get("name", "")
        need(re.fullmatch(r"[A-Z][A-Z0-9_]*", name or "") is not None, f"bad phrase rule name {name!r}")
        need(name not in seen, f"duplicate rule name {name}")
        seen.add(name)
        need(rule.get("speaker") == "agent", f"{name}: only speaker 'agent' is supported")
        need(rule.get("patterns"), f"{name}: needs at least one pattern")
    for pattern in _all_patterns(policy):
        try:
            re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"invalid policy {source}: bad pattern {pattern!r}: {exc}") from None


def _all_patterns(policy: dict):
    tags = policy["tags"]
    for group in ("agent", "customer"):
        for patterns in tags[group].values():
            yield from patterns
    yield from tags["sensitive"]
    for rule in policy.get("phrase_rules", []):
        yield from rule["patterns"]


POLICY_PATH = Path(os.environ.get("AUDIT_POLICY") or DEFAULT_PATH)
POLICY = load(POLICY_PATH)
