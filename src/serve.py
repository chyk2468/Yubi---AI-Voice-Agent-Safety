"""Live mode: an HTTP server that audits call events the moment they are posted.

    python -m src.serve [--port 8080] [--state state.db]

  POST /events        a JSON event, or a JSON list of events; returns the flags at once
  GET  /flags?since=N flags raised since flag number N (used by the live page)
  GET  /health        liveness and counters
  GET  /              live page: flags appear as they are raised; a button replays a sample call

Standard library only. One lock serialises auditing, so each customer's events are
processed in the order they arrive.
"""

import argparse
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import perf_counter_ns
from urllib.parse import parse_qs, urlparse

from .auditor import Auditor, rule_names
from .pipeline import evidence, validate_event

MAX_BODY = 1_000_000
MAX_KEPT_FLAGS = 10_000
SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "recorded_calls.jsonl"


MAX_KEPT_EVENTS = 5_000


class LiveAuditor:
    def __init__(self, state_path=None):
        self.auditor = Auditor(state_path=state_path)
        self.lock = threading.Lock()
        self.flags: list[dict] = []
        self.dropped = 0          # flags trimmed from memory (their numbers stay valid)
        self.events = 0
        self.log: list[dict] = []  # recent events with their flags, for the live page
        self.log_dropped = 0
        self.rule_counts: dict[str, int] = {}
        self.action_counts = {"block_call": 0, "escalate": 0, "alert": 0}
        self.recent_latency: list[float] = []
        self.flagged_events = 0

    def submit(self, events: list[dict]) -> list[dict]:
        for i, event in enumerate(events):
            validate_event(event, f"event {i}")
        raised = []
        with self.lock:
            for event in events:
                started = perf_counter_ns()
                mask = self.auditor.ingest(event)
                elapsed = perf_counter_ns() - started
                entry = {"n": self.events, "type": event["type"], "call_id": event["call_id"],
                         "customer_id": event["customer_id"], "latency_us": round(elapsed / 1000, 1), "flags": []}
                if event["type"] == "call_start":
                    entry.update(day=event["day"], hour=event["hour"])
                elif event["type"] == "turn":
                    entry.update(speaker=event["speaker"], text=event["text"])
                for rule in rule_names(mask):
                    record = evidence(event, rule, self.events, elapsed)
                    record["flag_no"] = self.dropped + len(self.flags)
                    self.flags.append(record)
                    raised.append(record)
                    entry["flags"].append({"rule": rule, "action": record["action"], "why": record["why"]})
                    self.rule_counts[rule] = self.rule_counts.get(rule, 0) + 1
                    self.action_counts[record["action"]] = self.action_counts.get(record["action"], 0) + 1
                if entry["flags"]:
                    self.flagged_events += 1
                self.log.append(entry)
                self.recent_latency.append(elapsed / 1000)
                self.events += 1
            if len(self.flags) > MAX_KEPT_FLAGS:
                cut = len(self.flags) - MAX_KEPT_FLAGS
                del self.flags[:cut]
                self.dropped += cut
            if len(self.log) > MAX_KEPT_EVENTS:
                cut = len(self.log) - MAX_KEPT_EVENTS
                del self.log[:cut]
                self.log_dropped += cut
            del self.recent_latency[:-2000]
        return raised

    def since(self, n: int) -> dict:
        with self.lock:
            start = max(0, n - self.dropped)
            return {"next": self.dropped + len(self.flags), "events": self.events, "flags": self.flags[start:]}

    def feed(self, n: int) -> dict:
        """Events (with their flags) since event number n, plus running totals for the live page."""
        with self.lock:
            start = max(0, n - self.log_dropped)
            lat = sorted(self.recent_latency)
            p50 = round(lat[len(lat) // 2], 1) if lat else 0.0
            return {"next": self.log_dropped + len(self.log), "events": self.events,
                    "flags": self.dropped + len(self.flags), "flagged_events": self.flagged_events,
                    "rules": dict(self.rule_counts),
                    "actions": dict(self.action_counts), "p50_us": p50, "entries": self.log[start:start + 500]}


def _console(line: str) -> None:
    """Print a flag without ever failing the request (e.g. non-ASCII text on a cp1252 console)."""
    try:
        encoding = sys.stdout.encoding or "utf-8"
        print(line.encode(encoding, "backslashreplace").decode(encoding), flush=True)
    except (OSError, ValueError):   # closed or detached console: the HTTP response matters more
        pass


def render_page(sample_lines: list[str], api_base: str = "") -> str:
    """The live page. api_base is empty when served by this server (same origin), or the
    backend URL when the page is hosted elsewhere (for example a static site on Vercel)."""
    return (_PAGE.replace("__SAMPLE__", json.dumps(sample_lines).replace("</", "<\\/"))
            .replace("__API_BASE__", api_base.rstrip("/")))


def allowed_origins() -> list[str]:
    """Origins allowed to call the API from a browser. ALLOWED_ORIGINS is a comma-separated
    list; unset means any origin (fine for a public demo with no credentials)."""
    raw = os.environ.get("ALLOWED_ORIGINS", "*")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def make_handler(live: LiveAuditor, sample_lines: list[str], echo: bool = True):
    page = render_page(sample_lines)
    origins = allowed_origins()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):   # keep the console for flags, not access logs
            pass

        def _cors(self):
            origin = (self.headers.get("Origin") or "").rstrip("/")
            if "*" in origins:
                self.send_header("Access-Control-Allow-Origin", "*")
            elif origin in origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")

        def _send(self, status: int, body, content_type="application/json"):
            data = body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self._cors()
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self):   # CORS preflight for POST /events with a JSON body
            self.send_response(204)
            self._cors()
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_HEAD(self):   # some uptime checkers use HEAD
            self.send_response(200 if urlparse(self.path).path in ("/", "/health") else 404)
            self._cors()
            self.end_headers()

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                return self._send(200, page, "text/html")
            if url.path == "/health":
                return self._send(200, {"ok": True, "events": live.events})
            if url.path in ("/flags", "/feed"):
                try:
                    n = int(parse_qs(url.query).get("since", ["0"])[0])
                except ValueError:
                    return self._send(400, {"error": "since must be an integer"})
                return self._send(200, live.since(n) if url.path == "/flags" else live.feed(n))
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if urlparse(self.path).path != "/events":
                return self._send(404, {"error": "not found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._send(400, {"error": "bad Content-Length"})
            if length <= 0 or length > MAX_BODY:
                return self._send(413 if length > MAX_BODY else 400,
                                  {"error": f"body must be 1 to {MAX_BODY} bytes"})
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                return self._send(400, {"error": f"not valid JSON: {exc}"})
            events = payload if isinstance(payload, list) else [payload]
            try:
                raised = live.submit(events)
            except ValueError as exc:
                return self._send(400, {"error": str(exc)})
            if echo:
                for flag in raised:
                    _console(f"FLAG  {flag['call_id']}  {flag['rule']}  [{flag['action']}]  |  {flag['evidence']}")
            return self._send(200, {"accepted": len(events), "flags": raised})

    return Handler


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Live safety audit server for voice-agent call events.")
    # Cloud hosts (Render, Docker) pass the port in $PORT and need 0.0.0.0; locally stay on loopback.
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    parser.add_argument("--state", type=Path, help="SQLite file that keeps opt-outs and call counts across restarts")
    args = parser.parse_args(argv)
    try:
        sample = [line for line in SAMPLE.read_text(encoding="utf-8").splitlines() if line.strip()]
        server = ThreadingHTTPServer((args.host, args.port), make_handler(LiveAuditor(args.state), sample))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Live auditor on http://{args.host}:{args.port}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


_PAGE = (Path(__file__).with_name("live.html")).read_text(encoding="utf-8")



if __name__ == "__main__":
    raise SystemExit(main())
