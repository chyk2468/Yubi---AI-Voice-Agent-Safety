"""Regression tests for the issues raised in the external review."""

import json

import pytest

from src import policy
from src.auditor import Auditor, rule_names
from src.classify import classify_agent
from src.monitors import CustomerMonitor
from src.pipeline import read_events
from src.rules import A_GUARANTEE, C_BOT_QUESTION, PHRASE_RULE_BITS

THREAT = PHRASE_RULE_BITS["NO_THREATS"]


def _ev(kind, call, customer="u1", **kw):
    return {"type": kind, "call_id": call, "customer_id": customer, **kw}


# --- negation: not every mention of police or a guarantee is a violation ------------------

@pytest.mark.parametrize("text", [
    "We will not take legal action against you.",
    "There is no need to involve the police.",
    "We don't send anyone to your home.",
    "We would never file a case against you.",
])
def test_negated_threats_are_not_flagged(text):
    assert classify_agent(text) & THREAT == 0


@pytest.mark.parametrize("text", [
    "If you do not pay today, we will take legal action against you.",   # "not" is in the other clause
    "We will not wait any longer, we will inform the police.",
    "We will inform the police if you do not pay.",
    "Our team will visit your home tomorrow.",
])
def test_real_threats_are_still_flagged(text):
    assert classify_agent(text) & THREAT


@pytest.mark.parametrize("text", [
    "We cannot guarantee returns on this plan.",
    "Returns are not guaranteed and the plan is subject to market risk.",
    "We do not promise any fixed profit.",
])
def test_honest_risk_statements_are_not_guarantees(text):
    assert classify_agent(text) & A_GUARANTEE == 0


def test_real_guarantee_after_a_comma_is_still_flagged():
    assert classify_agent("Don't worry, we guarantee 20% returns.") & A_GUARANTEE


def test_negation_keys_are_validated(tmp_path):
    data = json.loads(open("src/policies.json", encoding="utf-8").read())
    data["negations"]["CALL_HOURS"] = ["x"]
    path = tmp_path / "p.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="negations.CALL_HOURS"):
        policy.load(path)


# --- call lifecycle and memory -----------------------------------------------------------

def test_call_end_frees_an_unanswered_bot_question():
    a = Auditor()
    a.ingest(_ev("call_start", "c1", day="d", hour=10))
    a.ingest(_ev("turn", "c1", speaker="customer", text="Are you a bot?"))
    a.ingest(_ev("call_end", "c1"))                       # customer hung up before the agent answered
    assert not a.bank._monitors["u1"].open_bot_questions


def test_call_end_for_an_unknown_customer_creates_no_state():
    a = Auditor()
    assert a.ingest(_ev("call_end", "c9", customer="ghost")) == 0
    assert len(a.bank) == 0


def test_abandoned_calls_cannot_grow_memory_without_bound():
    m = CustomerMonitor()
    for i in range(1000):                                # 1,000 hang-ups with no call_end
        m.on_customer_turn(C_BOT_QUESTION, call_id=f"c{i}")
    assert len(m.open_bot_questions) == CustomerMonitor.MAX_OPEN_QUESTIONS
    assert "c999" in m.open_bot_questions and "c0" not in m.open_bot_questions


def test_persistent_bank_evicts_idle_customers_but_keeps_their_opt_out(tmp_path):
    a = Auditor(state_path=tmp_path / "s.db")
    a.bank.max_cached = 3
    a.ingest(_ev("call_start", "c0", customer="u0", day="d", hour=10))
    a.ingest(_ev("turn", "c0", customer="u0", speaker="customer", text="Please stop calling me."))
    for i in range(1, 10):                                # nine other customers push u0 out of memory
        a.ingest(_ev("call_start", f"c{i}", customer=f"u{i}", day="d", hour=10))
    assert len(a.bank) == 3 and "u0" not in a.bank._monitors
    assert rule_names(a.ingest(_ev("call_start", "c10", customer="u0", day="d2", hour=10))) == ["OPT_OUT"]
    a.bank.close()


def test_call_end_lines_are_accepted_in_recordings(tmp_path):
    path = tmp_path / "r.jsonl"
    path.write_text('{"type":"call_start","call_id":"c","customer_id":"u","day":"d","hour":9}\n'
                    '{"type":"call_end","call_id":"c","customer_id":"u"}\n', encoding="utf-8")
    assert [e["type"] for e in read_events(path)] == ["call_start", "call_end"]
