**Problem Number & Title:** Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** Yashwant Kumar Chitchula
**Institution & Roll Identifier:** Vellore Institute of Technology | 23BAI1520
**GitHub Repository Link:** https://github.com/chyk2468/Yubi---AI-Voice-Agent-Safety
**Target Commit Hash:** 0c061113455f5d383f110522d391e679e0041b2b

## 1. Problem Definition
Voice agents make about 100,000 calls a day, and every call must satisfy policy and safety rules. The PDF lists no policies, so I defined eleven as stated assumptions.

## 2. Solution Approach with Use Case
1. Events (call start, turn, call end) arrive over HTTP, from a benchmark stream, or from a recorded JSONL file.
2. Policy regular expressions tag each turn; negations are checked per clause.
3. A per-customer monitor reports the rules that event breaks.
4. Each flag carries evidence, reason, latency and an action (`block_call`, `escalate`, `alert`) for the connected dialer or reviewers to enforce.

*Use case:* a customer says "stop calling me" on Monday. A later pitch is flagged on that turn; a Tuesday call attempt is flagged OPT_OUT with `block_call`, even after a restart.

*Trade-off:* rules give proof and speed but catch only wording they encode. An LLM judge is slower and not repeatable.

## 3. User Interface Design
Tabbed live app (`python -m src.serve`): overview, calls, alerts, analytics, try-it playground. Live: https://yubi-voice-safety.vercel.app

## 4. System Architecture and Technical Approach
*Formulation.* A customer's history is a sequence of events; each rule is a finite-state monitor over it. State: `opted_out` (sticky), daily call counts, open bot questions per call.

*Policy-as-code.* Thresholds, patterns, negations, actions and phrase rules live in `policies.json`; NO_THREATS, OTP requests, abuse, third-party disclosure and impersonation were added without code changes.

*Memory.* `call_end` frees per-call state; open questions are capped per customer; with SQLite state, idle customers are evicted from memory and reloaded on demand.

## 5. Invariants, Concurrency and Edge Conditions
Detected invariants: any call attempt or pitch after an opt-out; calls outside 09:00–20:59; over two attempts per customer per day; a false human claim in the next agent turn after the customer questions its identity (AI_DISCLOSURE); guaranteed-return claims; sensitive identifiers read back; threats; OTP requests, abuse, third-party disclosure and impersonation.

Verification: an independent batch reference restates each rule. Monitors match it on all 111,111 histories of up to five events (exhaustive, bounded) and 800 Hypothesis cases. Interleaving customers never changes results. This proves state isolation, not parallel throughput: the live server serialises auditing behind one lock. Optional git hooks enforce the challenge rules when enabled.

Edge cases (165 tests): negated threats and guarantees; hang-ups; opt-out across restarts; overlapping calls; malformed input.

## 6. Empirical Benchmarks
Windows 11, CPython 3.11.9, seeded synthetic data. In-distribution: 100,001 calls, 446,062 events.

| Rule | Final set, first patterns | Final set, widened patterns |
|---|---|---|
| OPT_OUT | 0.00 | 1.00 |
| CALL_HOURS | 1.00 | 1.00 |
| FREQ_CAP | 1.00 | 1.00 |
| AI_DISCLOSURE | 0.23 | 1.00 |
| NO_GUARANTEE | 0.00 | 1.00 |
| NO_SENSITIVE_ID | 0.64 | 1.00 |
| NO_THREATS | 0.00 | 1.00 |

Values are recall; false alarms are zero on every set. The final set was written before widening. Caveat: each set has one to three phrasings per rule and one author, so 1.00 is not evidence of real-world recall. The four newest rules are covered by targeted tests, not these sets.

*Semantic experiment:* a trigram fallback added no recall and 1,237 false threat alarms, so it is off.

| What was measured | Result |
|---|---|
| Core engine, in memory (parsed events) | p50 6.7 µs, p99 15.0 µs, 164,986 events/s |
| HTTP, one event per request | p50 0.75 ms, 1,261 events/s |
| HTTP, one event per request, SQLite | p50 0.88 ms, 1,053 events/s |
| HTTP, batches of 60, SQLite | 20,527 events/s |
| Full benchmark command (fresh clone) | about 12 s; Docker about 7 s |

Every true positive was flagged on its violating event. Docker reproduced identical flag hashes. Not measured: real transcripts or speech-to-text.

## 7. Trade-off Analysis and Scalability Limits
- Indirect wording still escapes. A learned model could propose tags while rules decide.
- At 10× (projected, not measured): about 51 events per second, within measured single-request HTTP capacity. Beyond that: shard by customer hash, one lock per shard, shared opt-out store.

## 8. AI Assistance Audit Log
- AI tools: Claude (Anthropic) through Claude Code, for code, tests and this write-up.
- Flawed output 1: Claude's first guarantee pattern missed "We guarantee 20% returns"; fixed with a bounded gap.
- Flawed output 2: Claude's trigram semantic layer produced 1,237 false alarms on untouched data, so it was disabled, not retuned.
- Flawed output 3: Claude's widened patterns flagged negated sentences ("we will not take legal action"); clause-level negation tests caught and fixed this.
