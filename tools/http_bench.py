"""Measure the live HTTP service end to end (JSON + HTTP + auditing, optional SQLite).

    python -m tools.http_bench [--state state.db]

Starts the server in-process on a free port, posts events from the synthetic generator,
and reports per-request latency and end-to-end events per second. Single process,
loopback network; the auditing lock serialises events, so this is not a parallel test.
"""

import argparse
import json
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

from src.generator import Config, generate_batches
from src.serve import LiveAuditor, make_handler


def _events(n):
    out = []
    for batch in generate_batches(Config(calls=n // 4, seed=99)):
        for e in batch:
            e = {k: v for k, v in e.items() if k != "labels"}
            out.append(e)
            if len(out) >= n:
                return out
    return out


def _post(url, body):
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    with urllib.request.urlopen(req) as r:
        r.read()
    return (time.perf_counter() - started) * 1e6


def bench(state, batch, n):
    live = LiveAuditor(state_path=state)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(live, [], echo=False))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/events"
    events = _events(n)
    bodies = [json.dumps(events[i:i + batch]).encode() for i in range(0, len(events), batch)]
    lat = []
    started = time.perf_counter()
    for body in bodies:
        lat.append(_post(url, body))
    elapsed = time.perf_counter() - started
    httpd.shutdown()
    httpd.server_close()
    lat.sort()
    return {"batch": batch, "requests": len(bodies), "events": len(events),
            "request_p50_us": round(lat[len(lat) // 2]), "request_p99_us": round(lat[int(len(lat) * .99)]),
            "events_per_s": round(len(events) / elapsed)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state")
    p.add_argument("--events", type=int, default=20_000)
    a = p.parse_args()
    for batch in (1, 60):
        n = a.events if batch > 1 else min(a.events, 3_000)
        print(json.dumps({"sqlite": bool(a.state), **bench(a.state, batch, n)}))


if __name__ == "__main__":
    main()
