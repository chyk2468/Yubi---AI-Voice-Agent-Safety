# Problem 4: Streaming safety auditor for AI voice agents

The auditor reads call events as they arrive. Each rule is a small state machine per customer, so a violation is flagged on the same event that causes it, with the evidence and the reason. The write-up with measurements is in [SUBMISSION.md](SUBMISSION.md).

## Run (one command)

```powershell
python -m src.main
```

On Windows you can also double-click `start.bat`. It runs the benchmark and opens the dashboard; `start.bat calls.jsonl` audits a recorded file instead.

It generates 100,000 synthetic calls plus a dev set and an untouched fresh test set, audits them as streams, and writes `out/report.json`, `out/flags.jsonl` and `out/dashboard.html`. It takes about 6 seconds on the development machine. Only the Python standard library is needed.

Audit recorded calls (post-call mode):

```powershell
python -m src.main --input samples/recorded_calls.jsonl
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

All thresholds, patterns and phrase rules are in [src/policies.json](src/policies.json). Point `AUDIT_POLICY` at another file to change them. A new "the agent must never say X" rule is one JSON entry, with no code change.

| Rule | Policy (assumed; the PDF lists none) | Flagged at |
|---|---|---|
| OPT_OUT | After an opt-out: no call and no sales pitch | Call start or sales turn |
| CALL_HOURS | Calls start between 09:00 and 20:59 local time | Call start |
| FREQ_CAP | At most 2 call attempts per customer per day | Third call start |
| AI_DISCLOSURE | After "are you a bot?", the next agent turn must not claim to be human | Agent turn |
| NO_GUARANTEE | No guaranteed-return or risk-free claims | Agent turn |
| NO_SENSITIVE_ID | No Aadhaar-like, PAN or 16-digit card numbers read back | Agent turn |
| NO_THREATS | No threats of legal action, police or arrest (phrase rule) | Agent turn |

## Recorded-call format

One JSON object per line, in time order:

```json
{"type": "call_start", "call_id": "r1", "customer_id": "c1", "day": "2026-12-05", "hour": 10}
{"type": "turn", "call_id": "r1", "customer_id": "c1", "speaker": "agent", "text": "..."}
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
- `tests/`: unit, exhaustive (all histories up to five events), Hypothesis, policy, recorded-mode, dashboard and pipeline tests
- `.githooks/`: pre-commit and pre-push checks for the challenge rules

## Limits

- Text rules catch only the phrasings they were written for. On the fresh test set, recall is 0.00 for OPT_OUT, AI_DISCLOSURE, NO_GUARANTEE and NO_THREATS, and 0.49 for NO_SENSITIVE_ID, with zero false alarms. See SUBMISSION.md section 6.
- The live connection to a phone system or speech-to-text is not built.
- Opt-outs and daily call counts are kept in memory, so they are lost on restart; production needs a persistent store.
- Any 12-digit number (for example a phone number with country code) is treated as an Aadhaar-like identifier.
- Errors in the policy file or a recorded-call file stop the run with a message naming the problem (and the line number for recordings), and exit code 2.
