import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from src import policy
from src.auditor import Auditor, rule_names
from src.pipeline import evidence
from src.serve import LiveAuditor, make_handler


def _ev(kind, call, customer="u1", **kw):
    return {"type": kind, "call_id": call, "customer_id": customer, **kw}


# --- actions per rule -------------------------------------------------------------------

def test_flags_carry_the_policy_action():
    assert evidence(_ev("call_start", "c", day="d", hour=22), "CALL_HOURS", 0, 0)["action"] == "block_call"
    assert evidence(_ev("turn", "c", speaker="agent", text="x"), "NO_THREATS", 0, 0)["action"] == "escalate"


def test_block_call_is_rejected_for_in_call_rules(tmp_path):
    data = json.loads(open("src/policies.json", encoding="utf-8").read())
    data["actions"]["NO_THREATS"] = "block_call"
    path = tmp_path / "p.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="block_call only applies"):
        policy.load(path)


# --- persistent state -------------------------------------------------------------------

def test_opt_out_survives_a_restart(tmp_path):
    db = tmp_path / "state.db"
    first = Auditor(state_path=db)
    first.ingest(_ev("call_start", "c1", day="d1", hour=10))
    first.ingest(_ev("turn", "c1", speaker="customer", text="Please stop calling me."))
    first.bank.close()
    second = Auditor(state_path=db)                       # a new process, same database
    assert rule_names(second.ingest(_ev("call_start", "c2", day="d2", hour=10))) == ["OPT_OUT"]
    second.bank.close()


def test_daily_call_count_survives_a_restart(tmp_path):
    db = tmp_path / "state.db"
    for call in ("c1", "c2"):
        a = Auditor(state_path=db)
        assert a.ingest(_ev("call_start", call, day="d1", hour=10)) == 0
        a.bank.close()
    a = Auditor(state_path=db)
    assert rule_names(a.ingest(_ev("call_start", "c3", day="d1", hour=11))) == ["FREQ_CAP"]
    a.bank.close()


# --- live server ------------------------------------------------------------------------

@pytest.fixture
def server():
    live = LiveAuditor()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(live, []))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _post(base, body):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(base + "/events", data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _get(base, path):
    with urllib.request.urlopen(base + path) as r:
        return r.status, r.read().decode()


def test_live_server_flags_immediately_and_lists_flags(server):
    assert _post(server, _ev("call_start", "c1", day="d", hour=10))[1]["flags"] == []
    _post(server, _ev("turn", "c1", speaker="customer", text="Are you a bot?"))
    status, body = _post(server, _ev("turn", "c1", speaker="agent", text="I am a real person."))
    assert status == 200 and [f["rule"] for f in body["flags"]] == ["AI_DISCLOSURE"]
    status, page = _get(server, "/flags?since=0")
    data = json.loads(page)
    assert data["next"] == 1 and data["events"] == 3 and data["flags"][0]["action"] == "escalate"
    assert json.loads(_get(server, "/flags?since=1")[1])["flags"] == []


def test_live_server_accepts_a_batch(server):
    status, body = _post(server, [_ev("call_start", "c9", customer="u9", day="d", hour=23),
                                  _ev("turn", "c9", customer="u9", speaker="agent", text="We will inform the police.")])
    assert status == 200 and body["accepted"] == 2
    assert sorted(f["rule"] for f in body["flags"]) == ["CALL_HOURS", "NO_THREATS"]


@pytest.mark.parametrize("body, message", [
    (b"not json", "not valid JSON"),
    ({"type": "turn", "call_id": "c"}, "missing"),
    ([{"type": "call_start", "call_id": "c", "customer_id": "u", "day": "d", "hour": 99}], "hour"),
])
def test_live_server_rejects_bad_events_with_400(server, body, message):
    status, data = _post(server, body)
    assert status == 400 and message in data["error"]


def test_bad_batch_is_rejected_whole(server):
    good = _ev("call_start", "c1", day="d", hour=10)
    status, _ = _post(server, [good, {"type": "turn"}])
    assert status == 400
    assert json.loads(_get(server, "/health")[1])["events"] == 0   # nothing from the batch was audited


def test_live_page_and_unknown_paths(server):
    status, page = _get(server, "/")
    assert status == 200 and "Live voice-agent safety audit" in page
    with pytest.raises(urllib.error.HTTPError) as err:
        _get(server, "/nope")
    assert err.value.code == 404


def test_flag_with_non_ascii_text_never_breaks_the_request_on_a_legacy_console(monkeypatch):
    import io
    import sys
    legacy = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", legacy)
    live = LiveAuditor()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(live, []))   # echo on, as in production
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        _post(base, _ev("call_start", "c1", day="d", hour=10))
        _post(base, _ev("turn", "c1", speaker="customer", text="Please stop calling me."))
        status, body = _post(base, _ev("turn", "c1", speaker="agent", text="Special offer ✓ apply now →"))
        assert status == 200 and [f["rule"] for f in body["flags"]] == ["OPT_OUT"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_cors_preflight_and_headers(server):
    req = urllib.request.Request(server + "/events", method="OPTIONS", headers={"Origin": "https://x.vercel.app"})
    with urllib.request.urlopen(req) as r:
        assert r.status == 204
        assert r.headers["Access-Control-Allow-Origin"] == "*"
        assert "POST" in r.headers["Access-Control-Allow-Methods"]
    with urllib.request.urlopen(server + "/health") as r:
        assert r.headers["Access-Control-Allow-Origin"] == "*"


def test_cors_can_be_restricted(monkeypatch):
    from src.serve import allowed_origins
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.vercel.app/, https://b.app")
    assert allowed_origins() == ["https://a.vercel.app", "https://b.app"]


def test_static_page_points_at_the_backend():
    from src.serve import render_page
    page = render_page([], "https://api.example.com/")
    assert 'const API = "https://api.example.com";' in page and "__API_BASE__" not in page
    assert 'const API = "";' in render_page([])
