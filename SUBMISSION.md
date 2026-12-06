**Problem Number & Title:** Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Yashwant Kumar Chitchula
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BAI1520
**GitHub Repository Link:** https://github.com/chyk2468/Yubi---AI-Voice-Agent-Safety
**Target Commit Hash:** bb6645345ea70c5b298db3aa0596fbfd21861c99

## 1. Problem Definition
Voice agents make about 100,000 calls a day, and every call must satisfy policy and safety rules. The PDF lists no policies, so I defined seven as stated assumptions.

## 2. Solution Approach with Use Case
1. Events arrive live (HTTP server), as a benchmark stream, or from a recorded JSONL file.
2. Policy regular expressions tag each turn.
3. A per-customer monitor reports the rules that event breaks.
4. Each flag carries evidence, reason, latency and an action: `block_call`, `escalate` or `alert`.

*Use case:* a customer says "stop calling me" on Monday. A pitch later in that call is flagged on that turn; a Tuesday call is flagged OPT_OUT at its start, even after a restart.

*Trade-off:* rules give proof and speed but catch only wording they encode. An LLM judge is slower and not repeatable, so rules stay the verdict.

## 3. User Interface Design
A live page (`python -m src.serve`) shows flags as they arrive. `out/dashboard.html` shows metrics offline.

## 4. System Architecture and Technical Approach
*Formulation.* A customer's history is a sequence of events; each rule is a finite-state monitor over it. State: `opted_out` (sticky), daily call counts, and open bot questions per call.

*Policy-as-code.* Thresholds, patterns, actions and phrase rules live in `policies.json`. A new "never say X" rule is one JSON entry; NO_THREATS was added this way.

*Choices.* Bit masks, constant work per event, standard library only. Optional SQLite state keeps opt-outs and call counts across restarts. Average load is about 5 events per second.

## 5. Invariants, Concurrency and Edge Conditions
Invariants: no call or pitch after an opt-out; calls only 09:00–20:59; at most two attempts per customer per day; no human claim right after a bot question; no guaranteed-return claim; no sensitive identifier read back; no threats.

Verification: an independent batch reference restates each rule. Monitors match it on all 111,111 histories of up to five events (exhaustive, bounded) and on 800 random Hypothesis cases. Interleaving customers never changes results. Git hooks enforce the challenge rules on every commit.

Edge cases (127 tests): hour boundaries; opt-out across restarts; overlapping calls; curly quotes; lowercase PAN; tricky clean sentences; malformed input rejected with line numbers.

## 6. Empirical Benchmarks
Windows 10, CPython 3.11.9, one process, seeded synthetic data. In-distribution: 100,001 calls, 446,062 events, 18,518 violations. Dev, fresh and final sets: about 20,000 calls each.

| Rule | Final set, first patterns | Final set, widened patterns |
|---|---|---|
| OPT_OUT | 0.00 | 1.00 |
| CALL_HOURS | 1.00 | 1.00 |
| FREQ_CAP | 1.00 | 1.00 |
| AI_DISCLOSURE | 0.23 | 1.00 |
| NO_GUARANTEE | 0.00 | 1.00 |
| NO_SENSITIVE_ID | 0.64 | 1.00 |
| NO_THREATS | 0.00 | 1.00 |

Values are recall; false alarms are zero on every set. The final set was written before widening and never used to write patterns. Caveat: each set has only one to three phrasings per rule, and the same person wrote patterns and tests, so 1.00 is not evidence of real-world recall. Known misses stay as tests.

*Semantic experiment:* a trigram nearest-exemplar fallback added no recall and 1,237 false threat alarms on the fresh set, so it is off by default.

Latency per event: p50 8.4 µs, p99 20.0 µs; maximum 1.3 ms. Every true positive was flagged on its violating event. Throughput: 126,170 events per second; 100,000 calls in 4.4 s; full command about 9 s. The Docker image produced identical flag hashes to the local run.

Not measured: real speech-to-text input or real call transcripts.

## 7. Trade-off Analysis and Scalability Limits
- Wider patterns doubled per-event latency (4.5 to 8.4 µs at p50); still about 20,000× the average load.
- Indirect wording still escapes. A learned sentence model could propose tags while rules decide, measured on real labelled calls first.
- At 10× (1,000,000 calls a day): about 51 events per second, within one core. Bottlenecks: JSON parsing, I/O and SQLite writes; shard by customer hash.

## 8. AI Assistance Audit Log
- AI tools: Claude (Anthropic) through Claude Code, for code, tests and this write-up.
- Flawed output 1: Claude's first guarantee pattern required "guarantee" directly before "returns", missing "We guarantee 20% returns"; fixed with a bounded gap.
- Flawed output 2: Claude's trigram semantic layer showed no gain and 1,237 false alarms on untouched data, so it was disabled, not retuned on test data.
- Flawed output 3: Claude's widened patterns flagged clean sentences ("no risk of your data leaking"); tricky-sentence tests caught this and the patterns were narrowed.
