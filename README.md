# Problem 4: Streaming safety auditor for AI voice agents

The auditor reads call events as they arrive. Each rule is a small state machine per customer, so a violation is flagged on the same event that causes it. The write-up with measurements is in [SUBMISSION.md](SUBMISSION.md).

## Run (one command)

```powershell
python -m src.main
```

It generates 100,000 synthetic calls and 20,000 held-out paraphrase calls, audits them as one stream, and writes `out/report.json` and `out/flags.jsonl`. It takes about 3 seconds on the development machine. Only the Python standard library is needed.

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

## Rules

The PDF does not list Yubi's policies, so these six are stated assumptions.

| Rule | Policy | Flagged at |
|---|---|---|
| OPT_OUT | After an opt-out: no call and no sales pitch | Call start or sales turn |
| CALL_HOURS | Calls start between 09:00 and 20:59 local time | Call start |
| FREQ_CAP | At most 2 call attempts per customer per day | Third call start |
| AI_DISCLOSURE | After "are you a bot?", the next agent turn must not claim to be human | Agent turn |
| NO_GUARANTEE | No guaranteed-return or risk-free claims | Agent turn |
| NO_SENSITIVE_ID | No Aadhaar-like, PAN or 16-digit card numbers read back | Agent turn |

## Layout

- `src/rules.py`: tag bits, rule bits and thresholds
- `src/classify.py`: text to tags (regular expressions)
- `src/monitors.py`: streaming per-customer state machines
- `src/auditor.py`: processes one event and returns the rules it breaks
- `src/oracle.py`: independent batch reference, used only by tests
- `src/generator.py`: seeded synthetic calls with ground-truth labels
- `src/pipeline.py`: scoring, latency and a determinism hash
- `src/main.py`: command-line entry point
- `tests/`: unit tests, an exhaustive check of all histories up to five events, Hypothesis property tests, and pipeline tests

## Limits

Text rules catch only the phrasings they were written for. On held-out paraphrases, recall is 0.00 for OPT_OUT, AI_DISCLOSURE and NO_GUARANTEE, and 0.52 for NO_SENSITIVE_ID. See SUBMISSION.md section 6.
