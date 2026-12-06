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
    try:
        with open(path, encoding="utf-8-sig") as f:   # tolerate a UTF-8 BOM from Windows editors
            policy = json.load(f)
    except FileNotFoundError:
        raise ValueError(f"policy file not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid policy {path}: not valid JSON ({exc.msg}, line {exc.lineno})") from None
    _validate(policy, str(path))
    return policy


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_pattern_list(value) -> bool:
    return isinstance(value, list) and len(value) > 0 and all(isinstance(p, str) and p for p in value)


def _validate(policy, source: str) -> None:
    def need(cond, message):
        if not cond:
            raise ValueError(f"invalid policy {source}: {message}")

    need(isinstance(policy, dict), "top level must be a JSON object")
    hours = policy.get("calling_hours")
    need(isinstance(hours, dict) and _is_int(hours.get("start")) and _is_int(hours.get("end"))
         and 0 <= hours["start"] <= hours["end"] <= 23,
         "calling_hours needs integer start and end with 0 <= start <= end <= 23")
    need(_is_int(policy.get("max_calls_per_day")) and policy["max_calls_per_day"] >= 1,
         "max_calls_per_day must be a positive integer")
    tags = policy.get("tags")
    need(isinstance(tags, dict), "tags must be an object")
    for group, names in (("agent", ("SALES", "GUARANTEE", "HUMAN_CLAIM")), ("customer", ("OPTOUT", "BOT_QUESTION"))):
        need(isinstance(tags.get(group), dict), f"tags.{group} must be an object")
        for name in names:
            need(_is_pattern_list(tags[group].get(name)), f"tags.{group}.{name} must be a list of pattern strings")
    need(_is_pattern_list(tags.get("sensitive")), "tags.sensitive must be a list of pattern strings")
    rules = policy.get("phrase_rules", [])
    need(isinstance(rules, list), "phrase_rules must be a list")
    need(len(rules) <= MAX_PHRASE_RULES, f"at most {MAX_PHRASE_RULES} phrase rules")
    seen = set(CORE_RULES)
    for rule in rules:
        need(isinstance(rule, dict), "each phrase rule must be an object")
        name = rule.get("name")
        need(isinstance(name, str) and re.fullmatch(r"[A-Z][A-Z0-9_]*", name) is not None,
             f"bad phrase rule name {name!r} (use UPPER_SNAKE_CASE)")
        need(name not in seen, f"duplicate rule name {name}")
        seen.add(name)
        need(rule.get("speaker") == "agent", f"{name}: only speaker 'agent' is supported")
        need(_is_pattern_list(rule.get("patterns")), f"{name}: patterns must be a list of pattern strings")
    negations = policy.get("negations", {})
    need(isinstance(negations, dict), "negations must be an object")
    for name, patterns in negations.items():
        need(name in ("SALES", "GUARANTEE", "HUMAN_CLAIM") or name in seen - set(CORE_RULES),
             f"negations.{name}: only agent tags (SALES, GUARANTEE, HUMAN_CLAIM) or phrase rules can be negated")
        need(_is_pattern_list(patterns), f"negations.{name} must be a list of pattern strings")
    actions = policy.get("actions", {})
    need(isinstance(actions, dict), "actions must be an object")
    for name, action in actions.items():
        need(name in seen, f"actions.{name}: unknown rule")
        need(action in ("alert", "escalate", "block_call"), f"actions.{name} must be alert, escalate or block_call")
        need(action != "block_call" or name in ("OPT_OUT", "CALL_HOURS", "FREQ_CAP"),
             f"actions.{name}: block_call only applies to rules checked at call start")
    semantic = policy.get("semantic")
    if semantic is not None:
        need(isinstance(semantic, dict), "semantic must be an object")
        need(isinstance(semantic.get("enabled", False), bool), "semantic.enabled must be true or false")
        need(_is_number(semantic.get("threshold")) and 0 <= semantic["threshold"] <= 1,
             "semantic.threshold must be a number between 0 and 1")
        need(_is_number(semantic.get("margin")), "semantic.margin must be a number")
        exemplars = semantic.get("exemplars")
        need(isinstance(exemplars, dict), "semantic.exemplars must be an object")
        known = {"agent": {"SALES", "GUARANTEE", "HUMAN_CLAIM", "SENSITIVE", "NEUTRAL", *[r["name"] for r in rules]},
                 "customer": {"OPTOUT", "BOT_QUESTION", "NEUTRAL"}}
        for group in ("agent", "customer"):
            need(isinstance(exemplars.get(group), dict), f"semantic.exemplars.{group} must be an object")
            for name, texts in exemplars[group].items():
                need(name in known[group], f"semantic.exemplars.{group}.{name} is not a known tag")
                need(_is_pattern_list(texts), f"semantic.exemplars.{group}.{name} must be a list of strings")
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
    for patterns in policy.get("negations", {}).values():
        yield from patterns


POLICY_PATH = Path(os.environ.get("AUDIT_POLICY") or DEFAULT_PATH)
POLICY = load(POLICY_PATH)
