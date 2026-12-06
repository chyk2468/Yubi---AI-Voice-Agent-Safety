from pathlib import Path

import pytest

from src.pipeline import audit_file, read_events

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "recorded_calls.jsonl"


def test_sample_recording_flags_exactly_the_planted_violations():
    result = audit_file(SAMPLE, print_first=0)
    assert result["events"] == 13
    assert result["flags_per_rule"] == {
        "OPT_OUT": 2,          # sales pitch after opt-out, then a call the next day
        "CALL_HOURS": 1,       # 22:00 call
        "FREQ_CAP": 0,
        "AI_DISCLOSURE": 1,    # "I am a real person" right after "Are you a bot?"
        "NO_GUARANTEE": 0,
        "NO_SENSITIVE_ID": 1,  # Aadhaar read back
        "NO_THREATS": 1,       # legal action threat
        "NO_OTP_REQUEST": 0,
        "NO_ABUSE": 0,
        "NO_THIRD_PARTY_DISCLOSURE": 0,
        "NO_IMPERSONATION": 0,
    }


@pytest.mark.parametrize("line, message", [
    ("not json", "not valid JSON"),
    ('{"type": "call_pause"}', "type must be"),
    ('{"type": "turn", "call_id": "c"}', "missing"),
    ('{"type": "turn", "call_id": "c", "customer_id": "u", "speaker": "bot", "text": "hi"}', "speaker"),
    ('{"type": "call_start", "call_id": "c", "customer_id": "u", "day": "d", "hour": 25}', "hour"),
])
def test_malformed_lines_fail_with_line_numbers(tmp_path, line, message):
    path = tmp_path / "bad.jsonl"
    path.write_text('{"type": "call_start", "call_id": "c", "customer_id": "u", "day": "d", "hour": 9}\n'
                    + line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=rf":2: .*{message}"):
        list(read_events(path))
