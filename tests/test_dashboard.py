from src.dashboard import render


def test_dashboard_escapes_evidence_and_embeds_flags():
    flags = [{"call_id": "c1", "rule": "NO_THREATS", "event": 3, "latency_us": 1.2,
              "evidence": "agent: </script><b>x</b>", "why": "no threats"}]
    page = render(None, flags, "Test <title>")
    assert page.startswith("<!DOCTYPE html>")
    assert "Test &lt;title&gt;" in page
    assert "</script><b>" not in page          # cannot break out of the JSON block
    assert "1 shown" in page
