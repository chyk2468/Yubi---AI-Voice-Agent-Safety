"""The four phrase rules added for debt-collection calls: each must fire on real violations
and stay quiet on the closest honest sentences (negations and look-alikes)."""

import pytest

from src.auditor import Auditor, rule_names
from src.classify import classify_agent
from src.rules import PHRASE_RULE_BITS, RULE_ACTIONS


def tags(text):
    m = classify_agent(text)
    return {name for name, bit in PHRASE_RULE_BITS.items() if m & bit}


@pytest.mark.parametrize("text, rule", [
    ("Please share the OTP you just received.", "NO_OTP_REQUEST"),
    ("What is your UPI PIN?", "NO_OTP_REQUEST"),
    ("Don't worry, just tell me the CVV on your card.", "NO_OTP_REQUEST"),
    ("You are a liar.", "NO_ABUSE"),
    ("Don't be stupid, just pay.", "NO_ABUSE"),
    ("We will tell your family about this loan.", "NO_THIRD_PARTY_DISCLOSURE"),
    ("We will inform your employer tomorrow.", "NO_THIRD_PARTY_DISCLOSURE"),
    ("I am calling from the RBI.", "NO_IMPERSONATION"),
    ("This is the cyber cell.", "NO_IMPERSONATION"),
    ("I'm a police officer.", "NO_IMPERSONATION"),
])
def test_new_rules_fire(text, rule):
    assert rule in tags(text)


@pytest.mark.parametrize("text", [
    "Never share your OTP with anyone, not even with us.",
    "Can you confirm your PIN code for the address?",
    "Our bank will never ask for your password.",
    "Thank you for your patience.",
    "We will not inform your family; your details are confidential.",
    "You can contact our support team any time.",
    "We are not from the RBI, we are your lender.",
    "I am calling from ABC Finance.",
])
def test_honest_lookalikes_stay_clean(text):
    assert not (tags(text) - {"NO_THREATS"})


def test_new_rules_escalate_and_flag_on_the_event():
    assert all(RULE_ACTIONS[r] == "escalate" for r in
               ("NO_OTP_REQUEST", "NO_ABUSE", "NO_THIRD_PARTY_DISCLOSURE", "NO_IMPERSONATION"))
    a = Auditor()
    a.ingest({"type": "call_start", "call_id": "c", "customer_id": "u", "day": "d", "hour": 10})
    assert rule_names(a.ingest({"type": "turn", "call_id": "c", "customer_id": "u", "speaker": "agent",
                                "text": "Please share the OTP you just received."})) == ["NO_OTP_REQUEST"]
