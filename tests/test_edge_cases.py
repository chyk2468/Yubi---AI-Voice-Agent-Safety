"""Regression tests for the edge cases found in the robustness audit."""

import hashlib
import json
import os
import subprocess
import sys
from array import array
from pathlib import Path

import pytest

from src import policy
from src.auditor import Auditor, rule_names
from src.classify import classify_agent, classify_customer
from src.generator import Config
from src.pipeline import _score, audit_file, read_events
from src.rules import A_HUMAN_CLAIM, A_SENSITIVE, C_OPTOUT

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, env=None):
    return subprocess.run([sys.executable, "-m", "src.main", *args], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env={**os.environ, **(env or {})})


def write_lines(path, *lines, prefix=b""):
    path.write_bytes(prefix + "\n".join(lines).encode("utf-8") + b"\n")
    return path


START = '{"type":"call_start","call_id":"c","customer_id":"u","day":"d","hour":10}'


# --- classifier: real transcript formatting -------------------------------------------

@pytest.mark.parametrize("text", ["Don’t call me again.", "please stop  calling me", "please stop\ncalling me",
                                  "STOP CALLING ME"])
def test_opt_out_survives_quotes_spacing_and_case(text):
    assert classify_customer(text) & C_OPTOUT


def test_curly_apostrophe_human_claim_is_tagged():
    assert classify_agent("I’m a real person.") & A_HUMAN_CLAIM


@pytest.mark.parametrize("text", ["your pan is abcde1234f", "aadhaar 123456789012", "aadhaar 1234-5678-9012",
                                  "card 4111-1111-1111-1111", "card 4111 1111 1111 1111"])
def test_sensitive_identifier_formats(text):
    assert classify_agent(text) & A_SENSITIVE


@pytest.mark.parametrize("text", ["I do not call that a problem.", "Do not call it late, it is fine."])
def test_do_not_call_in_other_sense_is_not_an_opt_out(text):
    assert classify_customer(text) == 0


def test_ten_digit_phone_number_is_not_sensitive():
    assert classify_agent("Call us back on 9876543210.") == 0


# --- monitors: overlapping calls of one customer ----------------------------------------

def _ev(kind, call, **kw):
    base = {"type": kind, "call_id": call, "customer_id": "u"}
    base.update(kw)
    return base


def test_bot_question_in_one_call_does_not_leak_into_another():
    a = Auditor()
    a.ingest(_ev("call_start", "A", day="d", hour=10))
    a.ingest(_ev("call_start", "B", day="d", hour=10))
    a.ingest(_ev("turn", "B", speaker="customer", text="Are you a bot?"))
    assert a.ingest(_ev("turn", "A", speaker="agent", text="I am a real person.")) == 0


def test_new_call_does_not_clear_open_question_of_another_call():
    a = Auditor()
    a.ingest(_ev("call_start", "A", day="d", hour=10))
    a.ingest(_ev("turn", "A", speaker="customer", text="Are you a bot?"))
    a.ingest(_ev("call_start", "B", day="d", hour=11))
    assert rule_names(a.ingest(_ev("turn", "A", speaker="agent", text="I am a real person."))) == ["AI_DISCLOSURE"]


# --- scoring ----------------------------------------------------------------------------

def test_early_false_flag_is_not_counted_as_the_true_positive():
    truth = {("c1", "NO_THREATS"): 10}
    flags = [("c1", "NO_THREATS", 4, 100), ("c1", "NO_THREATS", 10, 100)]
    r = _score(Config(calls=1), 1, 11, truth, flags, array("q", [100] * 11), hashlib.sha256(), 0.1)
    assert r["per_rule"]["NO_THREATS"] == {"tp": 1, "fp": 1, "fn": 0, "precision": 0.5, "recall": 1.0}
    assert r["detection_delay_events"]["on_time"] == 1


def test_late_flag_counts_as_false_positive_and_miss():
    truth = {("c1", "OPT_OUT"): 3}
    r = _score(Config(calls=1), 1, 9, truth, [("c1", "OPT_OUT", 8, 100)], array("q", [100] * 9),
               hashlib.sha256(), 0.1)
    assert (r["per_rule"]["OPT_OUT"]["fp"], r["per_rule"]["OPT_OUT"]["fn"]) == (1, 1)
    assert r["detection_delay_events"]["max"] == 5


# --- recorded input validation ----------------------------------------------------------

def test_utf8_bom_file_is_accepted(tmp_path):
    path = write_lines(tmp_path / "bom.jsonl", START, prefix=b"\xef\xbb\xbf")
    assert [e["call_id"] for e in read_events(path)] == ["c"]


@pytest.mark.parametrize("line, message", [
    ('{"type":"turn","call_id":"c","customer_id":"u","speaker":"agent","text":null}', "text must be a string"),
    ('{"type":"turn","call_id":"c","customer_id":["u"],"speaker":"agent","text":"hi"}', "customer_id must be"),
    ('{"type":"call_start","call_id":"c","customer_id":"u","day":"d","hour":true}', "hour must be"),
    ('{"type":"call_start","call_id":"","customer_id":"u","day":"d","hour":9}', "call_id must be"),
    ("[1, 2]", "JSON object"),
])
def test_bad_field_types_are_rejected(tmp_path, line, message):
    path = write_lines(tmp_path / "bad.jsonl", START, line)
    with pytest.raises(ValueError, match=message):
        list(read_events(path))


def test_flags_carry_the_input_line_number(tmp_path):
    path = write_lines(tmp_path / "t.jsonl", START, "",
                       '{"type":"turn","call_id":"c","customer_id":"u","speaker":"agent","text":"We will inform the police."}')
    out = tmp_path / "flags.jsonl"
    with open(out, "w", encoding="utf-8") as sink:
        audit_file(path, flags_sink=sink, print_first=0)
    assert json.loads(out.read_text(encoding="utf-8").splitlines()[0])["line"] == 3


# --- policy validation ------------------------------------------------------------------

def _policy_with(tmp_path, change):
    data = json.loads((ROOT / "src" / "policies.json").read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "p.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize("change, message", [
    (lambda p: p["phrase_rules"][0].update(patterns="legal"), "list of pattern strings"),
    (lambda p: p.update(max_calls_per_day=True), "max_calls_per_day"),
    (lambda p: p.update(calling_hours={"start": "9", "end": 20}), "calling_hours"),
    (lambda p: p["semantic"].update(threshold="high"), "semantic.threshold"),
    (lambda p: p["semantic"]["exemplars"]["customer"].update(UNKNOWN=["x"]), "not a known tag"),
    (lambda p: p["tags"]["agent"].update(SALES=[]), "tags.agent.SALES"),
])
def test_policy_type_errors_are_reported_clearly(tmp_path, change, message):
    with pytest.raises(ValueError, match=message):
        policy.load(_policy_with(tmp_path, change))


def test_policy_with_bom_loads(tmp_path):
    path = tmp_path / "bom.json"
    path.write_bytes(b"\xef\xbb\xbf" + (ROOT / "src" / "policies.json").read_bytes())
    assert policy.load(path)["max_calls_per_day"] == 2


# --- command line -----------------------------------------------------------------------

@pytest.mark.parametrize("args, message", [
    (["--calls", "0"], "positive integer"),
    (["--calls", "-5"], "positive integer"),
    (["--heldout-calls", "0"], "positive integer"),
])
def test_cli_rejects_non_positive_counts(args, message):
    result = run_cli(*args)
    assert result.returncode == 2 and message in result.stderr


def test_cli_reports_missing_input_without_traceback(tmp_path):
    result = run_cli("--input", str(tmp_path / "nope.jsonl"), "--out", str(tmp_path / "o"))
    assert result.returncode == 2
    assert "input file not found" in result.stderr and "Traceback" not in result.stderr


def test_cli_reports_bad_policy_without_traceback(tmp_path):
    result = run_cli("--calls", "10", "--out", str(tmp_path / "o"), env={"AUDIT_POLICY": str(tmp_path / "none.json")})
    assert result.returncode == 2
    assert "policy file not found" in result.stderr and "Traceback" not in result.stderr


def test_cli_prints_non_ascii_evidence_on_a_legacy_console(tmp_path):
    path = write_lines(tmp_path / "te.jsonl", START,
                       '{"type":"turn","call_id":"c","customer_id":"u","speaker":"customer","text":"Please stop calling me."}',
                       '{"type":"turn","call_id":"c","customer_id":"u","speaker":"agent","text":"Special offer ✓ apply now →"}')
    result = run_cli("--input", str(path), "--out", str(tmp_path / "o"), env={"PYTHONIOENCODING": "cp1252"})
    assert result.returncode == 0, result.stderr
    assert "OPT_OUT" in result.stdout


def test_cli_small_benchmark_end_to_end(tmp_path):
    result = run_cli("--calls", "1", "--heldout-calls", "1", "--out", str(tmp_path / "o"))
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "o" / "dashboard.html").exists()
