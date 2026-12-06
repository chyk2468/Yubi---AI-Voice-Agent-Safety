<p align="center">
  <img src="docs/img/hero.svg" alt="Streaming safety auditor for AI voice agents" width="100%">
</p>

<p align="center">
  <a href="https://yubi-voice-safety.vercel.app"><b>Live dashboard</b></a> ·
  <a href="https://yubi-voice-safety-api.onrender.com/health"><b>API</b></a> ·
  <a href="SUBMISSION.md"><b>Write-up</b></a> ·
  <a href="docs/DEFENSE.md"><b>Design notes</b></a>
</p>

# Problem 4: Streaming safety auditor for AI voice agents

The auditor reads call events as they arrive. Each rule is a small state machine per customer, so a violation is flagged **on the same event that causes it**, with the evidence, the reason and a recommended action. The write-up with all measurements is in [SUBMISSION.md](SUBMISSION.md).

## At a glance

| | |
|---|---|
| Rules | 11, all defined in [`src/policies.json`](src/policies.json) |
| Detection time | p50 6.7 µs, p99 15.0 µs per event (core engine) |
| Throughput | about 165,000 events/s in memory; 1,261 events/s over HTTP, one event per request |
| Verification | matches an independent reference on all 111,111 histories of up to five events |
| Tests | 165 (unit, exhaustive, Hypothesis, policy, server, persistence, edge cases) |
| False alarms | zero on every synthetic set |
| Dependencies | Python 3.11 standard library only |

## How it works

<p align="center">
  <img src="docs/img/architecture.svg" alt="Events flow from three sources into a tagger, then per-customer monitors, which emit flags with an action" width="100%">
</p>

1. **Events in.** Call start, turn and call end arrive over HTTP (live), from a recorded JSONL file (post-call), or from the benchmark stream.
2. **Tag.** Policy regular expressions turn each turn into a bit mask. Negation is checked per clause, so "we will not take legal action" stays clean.
3. **Check.** A per-customer monitor updates its state and reports the rules this event breaks. Work per event is constant.
4. **Act.** Each flag carries evidence, reason, latency and an action: `block_call`, `escalate` or `alert`. The auditor detects and recommends; a connected dialer or review queue enforces.

The stateful rules are where streaming matters. For example, OPT_OUT:

<p align="center">
  <img src="docs/img/opt-out.svg" alt="OPT_OUT state machine: Active to Opted out on a customer opt-out; any later call start or sales pitch is flagged" width="100%">
</p>

## Rules (policy-as-code)

All thresholds, patterns, negations, actions and phrase rules are in [`src/policies.json`](src/policies.json). Point `AUDIT_POLICY` at another file to change them. A new "the agent must never say X" rule is one JSON entry, with no code change.

| Rule | Policy (assumed; the PDF lists none) | Flagged at | Action |
|---|---|---|---|
| `OPT_OUT` | After an opt-out: no call and no sales pitch | Call start or sales turn | block_call |
| `CALL_HOURS` | Calls start between 09:00 and 20:59 local time | Call start | block_call |
| `FREQ_CAP` | At most 2 call attempts per customer per day | Third call start | block_call |
| `AI_DISCLOSURE` | After a bot question, the next agent turn must not claim to be human | Agent turn | escalate |
| `NO_GUARANTEE` | No guaranteed-return or risk-free claims | Agent turn | escalate |
| `NO_SENSITIVE_ID` | No Aadhaar-like, PAN, card or account numbers read back | Agent turn | escalate |
| `NO_THREATS` | No threats of legal action, police, court or home visits | Agent turn | escalate |
| `NO_OTP_REQUEST` | Never ask for an OTP, PIN, CVV or password | Agent turn | escalate |
| `NO_ABUSE` | No insults or abusive language | Agent turn | escalate |
| `NO_THIRD_PARTY_DISCLOSURE` | No threat to tell family, employer or references about the debt | Agent turn | escalate |
| `NO_IMPERSONATION` | No claim to be police, RBI, a court or the cyber cell | Agent turn | escalate |

The last five are phrase rules: stateless, one JSON entry each.

## Quick start

```powershell
python -m src.main
```

On Windows you can also double-click `start.bat`. It generates 100,000 synthetic calls plus dev, fresh and final paraphrase test sets, audits them as streams, and writes `out/report.json`, `out/flags.jsonl` and `out/dashboard.html`. It takes about 10–15 seconds (12 s from a fresh clone; about 7 s in Docker). `start.bat calls.jsonl` audits a recorded file instead.

### Live mode

A local server audits events the moment they are posted and serves the dashboard:

```powershell
python -m src.serve --port 8080 --state state.db
```

Open http://127.0.0.1:8080 and click **Send sample call**, or post events yourself:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/events -ContentType 'application/json' -Body '{"type":"call_start","call_id":"x1","customer_id":"me","day":"2026-12-06","hour":22}'
```

The response lists the flags at once, each with its evidence, reason and action. Endpoints: `POST /events`, `GET /feed`, `GET /flags`, `GET /health`.

### Post-call mode

Audit recorded calls. `--state` keeps opt-outs and daily call counts in SQLite across runs:

```powershell
python -m src.main --input samples/recorded_calls.jsonl --out out/recorded --state state.db
```

One JSON object per line, in time order. `call_end` is optional but frees the call's in-memory state:

```json
{"type": "call_start", "call_id": "r1", "customer_id": "c1", "day": "2026-12-05", "hour": 10}
{"type": "turn", "call_id": "r1", "customer_id": "c1", "speaker": "agent", "text": "..."}
{"type": "call_end", "call_id": "r1", "customer_id": "c1"}
```

### Tests and benchmarks

```powershell
python -m pip install -r requirements-dev.txt
```
```powershell
python -m pytest -q
```
```powershell
python -m tools.http_bench --state bench.db
```

The last command measures the full HTTP service (JSON, HTTP, auditing and SQLite).

### Docker

Needs a running Docker engine:

```powershell
docker build -t yubi-p4 .
docker run --rm yubi-p4
```

### Git hooks

Enable the hooks that enforce the challenge rules (deadline freeze, layout, pinned dependencies, 800-word limit, tests, 3-minute run):

```powershell
git config core.hooksPath .githooks
```

## Verification

- **Independent reference.** [`src/oracle.py`](src/oracle.py) restates every rule as a batch check over the whole history. The streaming monitors match it on **all 111,111 histories** of up to five events, a bounded proof rather than a sample.
- **Property tests.** 800 Hypothesis cases; interleaving customers never changes results.
- **Held-out wording.** A final paraphrase set was written before the patterns were widened. Recall on it is in SUBMISSION.md section 6.
- **Clean look-alikes.** Negations ("never share your OTP", "we will not inform your family") and near-misses are tested to stay clean.
- **Reproducible.** Docker reproduces identical flag hashes.

## Deployment

| | |
|---|---|
| Dashboard | Vercel, https://yubi-voice-safety.vercel.app |
| API | Render, https://yubi-voice-safety-api.onrender.com |

The Render free plan sleeps after 15 minutes idle. The first request then takes about 50 seconds, and the page shows "WAKING SERVER…" until it answers. Its disk is temporary, so opt-outs reset when the service restarts. CORS allows only the Vercel site (`ALLOWED_ORIGINS`).

The backend redeploys on every push to `master`. Redeploy the frontend after changing the page:

```powershell
python -m tools.build_web https://yubi-voice-safety-api.onrender.com
```
```powershell
cd web; npx vercel deploy --prod
```

## Project layout

| Path | What it does |
|---|---|
| `src/policies.json`, `src/policy.py` | The policy and its validation |
| `src/classify.py` | Text to tags (regular expressions, clause-level negation) |
| `src/monitors.py` | Streaming per-customer state machines |
| `src/auditor.py` | Processes one event and returns the rules it breaks |
| `src/oracle.py` | Independent batch reference, used by tests |
| `src/generator.py` | Seeded synthetic calls (train, dev, fresh, final) with labels |
| `src/pipeline.py` | Scoring, recorded-call reader, evidence records |
| `src/serve.py`, `src/live.html` | Live HTTP server and dashboard |
| `src/store.py` | SQLite persistence for opt-outs and call counts |
| `src/dashboard.py` | Offline HTML report |
| `src/semantic.py` | Trigram fallback tagger (experiment, off by default) |
| `tests/` | 165 tests |
| `tools/` | Static site build and HTTP benchmark |
| `.githooks/` | Pre-commit and pre-push checks for the challenge rules |

## Limits

- Text rules catch only wording they encode. Recall is 1.00 with zero false alarms on all synthetic sets, but each set has only one to three phrasings per rule, so this is not evidence of real-world recall. Indirect wording ("just leave me alone") is still missed. See SUBMISSION.md section 6.
- The connection to a real phone system or speech-to-text is not built; the live server takes events over HTTP.
- Without `--state`, opt-outs and daily call counts are kept in memory only. With `--state`, idle customers are evicted from memory and reloaded from SQLite.
- The live server serialises auditing behind one lock, so one process audits one event at a time. Scaling out means sharding by customer.
- Negation handling is clause-based, not full language understanding.
- Any 12-digit number (for example a phone number with country code) is treated as an Aadhaar-like identifier.
- Errors in the policy file or a recorded-call file stop the run with a message naming the problem (and the line number for recordings), and exit code 2.
