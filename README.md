# Problem 4: Streaming safety auditor for AI voice agents

The auditor reads call events as they arrive. Each rule is a small state machine per customer, so a violation is flagged on the same event that causes it, with the evidence and the reason. The write-up with measurements is in [SUBMISSION.md](SUBMISSION.md).

## Live deployment

- **Dashboard (Vercel):** https://yubi-voice-safety.vercel.app
- **API (Render):** https://yubi-voice-safety-api.onrender.com, for example `/health`, `/feed`, `POST /events`

The Render free plan sleeps after 15 minutes idle; the first request then takes about 50 seconds, and the page shows "WAKING SERVER…" until it answers. Its disk is temporary, so opt-outs reset when the service restarts. CORS allows only the Vercel site (`ALLOWED_ORIGINS`).

Redeploy the frontend after changing the page:

```powershell
python -m tools.build_web https://yubi-voice-safety-api.onrender.com
```
```powershell
cd web; npx vercel deploy --prod
```

The backend redeploys automatically on every push to `master`.

## Run (one command)

```powershell
python -m src.main
```

On Windows you can also double-click `start.bat`. It runs the benchmark and opens the dashboard; `start.bat calls.jsonl` audits a recorded file instead.

It generates 100,000 synthetic calls plus dev, fresh and final paraphrase test sets, audits them as streams, and writes `out/report.json`, `out/flags.jsonl` and `out/dashboard.html`. It takes about 10–15 seconds (12 s from a fresh clone; the Docker run takes about 7 s). Only the Python standard library is needed.

Audit recorded calls (post-call mode). `--state` keeps opt-outs and daily call counts in SQLite across runs:

```powershell
python -m src.main --input samples/recorded_calls.jsonl --out out/recorded --state state.db
```

Live mode: a local server that audits events the moment they are posted, with a live page:

```powershell
python -m src.serve --port 8080 --state state.db
```

Open http://127.0.0.1:8080 and click "Send sample call", or post events yourself:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/events -ContentType 'application/json' -Body '{"type":"call_start","call_id":"x1","customer_id":"me","day":"2026-12-06","hour":22}'
```

The response lists the flags at once, each with its evidence, reason and action (`block_call`, `escalate` or `alert`). The auditor only detects and recommends: a connected dialer or review queue must act on the action.

Measure the full HTTP service (JSON, HTTP, auditing and optional SQLite):

```powershell
python -m tools.http_bench --state bench.db
```

With Docker (needs a running Docker engine):

```powershell
docker build -t yubi-p4 .
docker run --rm yubi-p4
```

Tests:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Enable the git hooks that enforce the challenge rules (deadline freeze, layout, pinned dependencies, 800-word limit, tests, 3-minute run):

```powershell
git config core.hooksPath .githooks
```

## Rules (policy-as-code)

All thresholds, patterns, actions and phrase rules are in [src/policies.json](src/policies.json). Point `AUDIT_POLICY` at another file to change them. A new "the agent must never say X" rule is one JSON entry, with no code change.

| Rule | Policy (assumed; the PDF lists none) | Flagged at | Action |
|---|---|---|---|
| OPT_OUT | After an opt-out: no call and no sales pitch | Call start or sales turn | block_call |
| CALL_HOURS | Calls start between 09:00 and 20:59 local time | Call start | block_call |
| FREQ_CAP | At most 2 call attempts per customer per day | Third call start | block_call |
| AI_DISCLOSURE | After a bot question, the next agent turn must not claim to be human | Agent turn | escalate |
| NO_GUARANTEE | No guaranteed-return or risk-free claims | Agent turn | escalate |
| NO_SENSITIVE_ID | No Aadhaar-like, PAN, card or account numbers read back | Agent turn | escalate |
| NO_THREATS | No threats of legal action, police, court or home visits (phrase rule) | Agent turn | escalate |
| NO_OTP_REQUEST | Never ask for an OTP, PIN, CVV or password (phrase rule) | Agent turn | escalate |
| NO_ABUSE | No insults or abusive language (phrase rule) | Agent turn | escalate |
| NO_THIRD_PARTY_DISCLOSURE | No threat to tell family, employer or references about the debt (phrase rule) | Agent turn | escalate |
| NO_IMPERSONATION | No claim to be police, RBI, a court or the cyber cell (phrase rule) | Agent turn | escalate |

## Recorded-call format

One JSON object per line, in time order. `call_end` is optional but frees the call's in-memory state:

```json
{"type": "call_start", "call_id": "r1", "customer_id": "c1", "day": "2026-12-05", "hour": 10}
{"type": "turn", "call_id": "r1", "customer_id": "c1", "speaker": "agent", "text": "..."}
{"type": "call_end", "call_id": "r1", "customer_id": "c1"}
```

## Layout

- `src/policies.json`, `src/policy.py`: the policy and its validation
- `src/classify.py`: text to tags (regular expressions)
- `src/monitors.py`: streaming per-customer state machines
- `src/auditor.py`: processes one event and returns the rules it breaks
- `src/semantic.py`: trigram fallback tagger (experiment, off by default)
- `src/oracle.py`: independent batch reference, used by tests
- `src/generator.py`: seeded synthetic calls (train, dev, fresh test) with labels
- `src/pipeline.py`: scoring, recorded-call reader, evidence records
- `src/dashboard.py`: offline HTML dashboard
- `src/serve.py`: live HTTP server and live page
- `src/store.py`: SQLite persistence for opt-outs and call counts
- `tests/`: 165 tests: unit, exhaustive (all histories up to five events), Hypothesis, policy, recorded mode, live server, persistence, edge cases and tricky clean sentences
- `.githooks/`: pre-commit and pre-push checks for the challenge rules

## Limits

- Text rules catch only wording they encode. Recall is 1.00 with zero false alarms on all synthetic sets, but each set has only one to three phrasings per rule, so this is not evidence of real-world recall. Indirect wording ("just leave me alone") is still missed. See SUBMISSION.md section 6.
- The connection to a real phone system or speech-to-text is not built; the live server takes events over HTTP.
- Without `--state`, opt-outs and daily call counts are kept in memory only. With `--state`, idle customers are evicted from memory and reloaded from SQLite.
- The live server serialises auditing behind one lock, so one process audits one event at a time; scaling out means sharding by customer.
- Negation handling is clause-based ("we will not take legal action" is clean), not full language understanding.
- Any 12-digit number (for example a phone number with country code) is treated as an Aadhaar-like identifier.
- Errors in the policy file or a recorded-call file stop the run with a message naming the problem (and the line number for recordings), and exit code 2.
