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


class LiveAuditor:
    def __init__(self, state_path=None):
        self.auditor = Auditor(state_path=state_path)
        self.lock = threading.Lock()
        self.flags: list[dict] = []
        self.dropped = 0          # flags trimmed from memory (their numbers stay valid)
        self.events = 0

    def submit(self, events: list[dict]) -> list[dict]:
        for i, event in enumerate(events):
            validate_event(event, f"event {i}")
        raised = []
        with self.lock:
            for event in events:
                started = perf_counter_ns()
                mask = self.auditor.ingest(event)
                elapsed = perf_counter_ns() - started
                for rule in rule_names(mask):
                    record = evidence(event, rule, self.events, elapsed)
                    record["flag_no"] = self.dropped + len(self.flags)
                    self.flags.append(record)
                    raised.append(record)
                self.events += 1
            if len(self.flags) > MAX_KEPT_FLAGS:
                cut = len(self.flags) - MAX_KEPT_FLAGS
                del self.flags[:cut]
                self.dropped += cut
        return raised

    def since(self, n: int) -> dict:
        with self.lock:
            start = max(0, n - self.dropped)
            return {"next": self.dropped + len(self.flags), "events": self.events, "flags": self.flags[start:]}


def make_handler(live: LiveAuditor, sample_lines: list[str]):
    page = _PAGE.replace("__SAMPLE__", json.dumps(sample_lines).replace("</", "<\\/"))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):   # keep the console for flags, not access logs
            pass

        def _send(self, status: int, body, content_type="application/json"):
            data = body.encode("utf-8") if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                return self._send(200, page, "text/html")
            if url.path == "/health":
                return self._send(200, {"ok": True, "events": live.events})
            if url.path == "/flags":
                try:
                    n = int(parse_qs(url.query).get("since", ["0"])[0])
                except ValueError:
                    return self._send(400, {"error": "since must be an integer"})
                return self._send(200, live.since(n))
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
            for flag in raised:
                print(f"FLAG  {flag['call_id']}  {flag['rule']}  [{flag['action']}]  |  {flag['evidence']}", flush=True)
            return self._send(200, {"accepted": len(events), "flags": raised})

    return Handler


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Live safety audit server for voice-agent call events.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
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


_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Live voice-agent safety audit</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>
body{font:14px/1.45 system-ui,Segoe UI,sans-serif;margin:0;background:#f6f7f9;color:#1d2330}
header{background:#1d2330;color:#fff;padding:16px 24px}h1{margin:0;font-size:19px}
main{padding:18px 24px;display:grid;gap:14px}.bar{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
button{background:#2f6fde;color:#fff;border:0;border-radius:6px;padding:7px 14px;cursor:pointer}
.stat{background:#fff;border-radius:8px;padding:8px 12px;box-shadow:0 1px 2px #0001}
.flag{background:#fff;border-left:4px solid #d9534f;border-radius:6px;padding:8px 10px;margin:6px 0;
font-family:Consolas,monospace;font-size:12.5px;animation:in .3s}
.a{display:inline-block;padding:1px 6px;border-radius:4px;color:#fff;font-size:11px;margin-left:6px}
.block_call{background:#b52b27}.escalate{background:#d98a00}.alert{background:#5b6475}
@keyframes in{from{opacity:0;transform:translateX(-8px)}to{opacity:1}}</style></head>
<body><header><h1>Live voice-agent safety audit</h1></header><main>
<div class="bar"><button id="demo">Send sample call</button>
<span class="stat">events audited: <b id="events">0</b></span><span class="stat">flags: <b id="count">0</b></span></div>
<div id="feed"></div></main>
<script>
const SAMPLE = __SAMPLE__; let next = 0;
function esc(s){const d=document.createElement('div');d.textContent=s;return d.innerHTML;}
async function poll(){
  try{const r=await fetch('/flags?since='+next);const d=await r.json();
    document.getElementById('events').textContent=d.events;
    for(const f of d.flags){const el=document.createElement('div');el.className='flag';
      el.innerHTML=`<b>${esc(f.rule)}</b><span class="a ${esc(f.action)}">${esc(f.action)}</span> &middot; call ${esc(f.call_id)} &middot; ${f.latency_us} &micro;s<br>${esc(f.evidence)}<br><span style="color:#5b6475">${esc(f.why)}</span>`;
      document.getElementById('feed').prepend(el);}
    next=d.next;document.getElementById('count').textContent=next;}catch(e){}
  setTimeout(poll,500);}
document.getElementById('demo').onclick=async()=>{
  const run=Date.now().toString(36);
  for(const line of SAMPLE){const ev=JSON.parse(line);ev.call_id=ev.call_id+'-'+run;ev.customer_id=ev.customer_id+'-'+run;
    await fetch('/events',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(ev)});
    await new Promise(r=>setTimeout(r,350));}};
poll();
</script></body></html>"""


if __name__ == "__main__":
    raise SystemExit(main())
