import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src import policy
from src.auditor import Auditor, rule_names
from src.pipeline import evidence

ROOT = Path(__file__).resolve().parents[1]


def _turn(text, speaker="agent"):
    return {"type": "turn", "call_id": "c1", "customer_id": "u1", "speaker": speaker, "text": text}


def test_default_policy_loads_and_defines_a_phrase_rule():
    assert policy.POLICY["calling_hours"] == {"start": 9, "end": 20}
    assert any(r["name"] == "NO_THREATS" for r in policy.POLICY["phrase_rules"])


def test_phrase_rule_from_policy_flags_immediately():
    a = Auditor()
    a.ingest({"type": "call_start", "call_id": "c1", "customer_id": "u1", "day": "d", "hour": 10})
    assert rule_names(a.ingest(_turn("If you do not pay, we will take legal action."))) == ["NO_THREATS"]


def test_flags_carry_evidence_and_reason():
    record = evidence(_turn("We will inform the police."), "NO_THREATS", 7, 1500)
    assert record["evidence"] == "agent: We will inform the police."
    assert "threaten" in record["why"]
    assert record["latency_us"] == 1.5


def test_new_rule_can_be_added_without_code_changes(tmp_path):
    custom = json.loads((ROOT / "src" / "policies.json").read_text(encoding="utf-8"))
    custom["phrase_rules"].append({"name": "NO_HARASSMENT", "speaker": "agent",
                                   "description": "No insults.", "patterns": ["\\bidiot\\b"]})
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(custom), encoding="utf-8")
    code = ("from src.auditor import Auditor, rule_names\n"
            "a = Auditor()\n"
            "a.ingest({'type':'call_start','call_id':'c','customer_id':'u','day':'d','hour':10})\n"
            "print(rule_names(a.ingest({'type':'turn','call_id':'c','customer_id':'u',"
            "'speaker':'agent','text':'You idiot, pay now.'})))")
    env = {**os.environ, "AUDIT_POLICY": str(path)}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "['NO_HARASSMENT']"


@pytest.mark.parametrize("change, message", [
    (lambda p: p.update(calling_hours={"start": 22, "end": 9}), "calling_hours"),
    (lambda p: p.update(max_calls_per_day=0), "max_calls_per_day"),
    (lambda p: p["phrase_rules"].append({"name": "OPT_OUT", "speaker": "agent", "patterns": ["x"]}), "duplicate"),
    (lambda p: p["phrase_rules"].append({"name": "BAD", "speaker": "agent", "patterns": ["("]}), "bad pattern"),
])
def test_invalid_policies_are_rejected(tmp_path, change, message):
    custom = json.loads((ROOT / "src" / "policies.json").read_text(encoding="utf-8"))
    change(custom)
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(custom), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        policy.load(path)
