**Problem Number & Title:** Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** [Your full name]
**Institution & Roll Identifier:** [College name | Roll number]
**GitHub Repository Link:** [Repository URL]
**Target Commit Hash:** [Commit SHA]

## 1. Problem Definition
Voice agents make about 100,000 calls a day, and every call must satisfy policy and safety rules. The PDF lists no policies, so I defined six as stated assumptions.

## 2. Solution Approach with Use Case
1. Events arrive as a stream: call starts (day, local hour) and turns (speaker, text).
2. Regular expressions tag each text turn.
3. A per-customer monitor updates its state and reports the rules that event breaks.
4. Each violation is logged immediately, with its event number and latency.

*Use case:* a customer says "stop calling me" on Monday. A pitch later in that call is flagged on that turn, and a Tuesday call is flagged OPT_OUT at its start.

*Trade-off:* rules give proof and speed but catch only phrasings they were written for. An LLM judge is slower and not repeatable, so rules stay the verdict.

## 3. User Interface Design
None. Output: a console line for the first flags, `out/flags.jsonl`, and `out/report.json`.

## 4. System Architecture and Technical Approach
*Formulation.* Each customer's history is a sequence of events, and each rule is a finite-state monitor over it. Per-customer state: `opted_out` (sticky), `bot_question_open`, and daily call counts.

*Choices.* Dictionaries keyed by customer, bit masks for tags, constant work per event. Standard library only, so nothing can break in a container. Average load is about 5 events per second, so CPython is far faster than needed.

## 5. Invariants, Concurrency and Edge Conditions
Invariants: I1 no call or sales pitch after an opt-out; I2 calls only from 09:00 to 20:59; I3 at most two attempts per customer per day; I4 no human claim right after a bot question; I5 no guaranteed-return or risk-free claim; I6 no sensitive identifier read back.

Verification: an independent batch reference restates each rule. Monitors match it on all 66,430 histories of up to five events (bounded, exhaustive) and on 800 random Hypothesis cases. Interleaving customers never changes results.

Concurrency: events from different customers may interleave, but each customer's events must arrive in order.

Edge cases: hour boundaries (8, 9, 20, 21); opt-out persisting across days; a bot question cleared by a new call; several rules broken by one turn.

## 6. Empirical Benchmarks
Environment: Windows 10, CPython 3.11.9, AMD64, one process, seeded synthetic data.

| Rule | In-distribution recall | Held-out recall |
|---|---|---|
| OPT_OUT | 1.00 | 0.00 |
| CALL_HOURS | 1.00 | 1.00 |
| FREQ_CAP | 1.00 | 1.00 |
| AI_DISCLOSURE | 1.00 | 0.00 |
| NO_GUARANTEE | 1.00 | 0.00 |
| NO_SENSITIVE_ID | 1.00 | 0.52 |

Held-out false alarms: zero for every rule. Data: in-distribution 100,000 calls, 444,542 events, 16,605 violations; held-out 20,000 calls, 88,883 events, 3,325 violations.

The in-distribution column only checks the pipeline, since the patterns came from the same templates. The held-out column is the honest estimate: text rules fail on unseen wording, while hour and call-count rules do not.

Latency per event (in memory, classify plus monitor), final run: in-distribution p50 3.2 µs, p99 7.3 µs, p99.9 23.9 µs, maximum 1.4 ms; held-out p50 3.1 µs, p99 6.9 µs, p99.9 19.1 µs, maximum 3.7 ms. The maxima are probably garbage-collection pauses, not investigated.

Detection delay: every flag was raised on its violating event (16,605 of 16,605 in-distribution; 1,186 of 1,186 held-out).

Throughput: 346,355 events per second in-distribution and 358,473 held-out, single process. The 100,000-call run takes 2.2 s; the full command about 3 s. Repeated runs gave identical flag hashes.

Not measured: live JSON parsing, network I/O, and the Docker build (engine not running).

## 7. Trade-off Analysis and Scalability Limits
- Rules versus learned classifiers: recall drops on unseen wording. A learned classifier could propose tags, with rules still deciding, once measured on held-out data.
- At 10× (1,000,000 calls a day): about 12 calls and 51 events per second, well within one core. Likely bottlenecks: JSON parsing, I/O and regex on long transcripts. Partitioning by customer hash keeps each customer's events in order.

## 8. AI Assistance Audit Log
- AI tools: Claude (Anthropic) through Claude Code, for code drafts, tests and this write-up. [Add any other tools you used.]
- Flawed output: Claude's first guarantee pattern required "guarantee" directly before "returns", so it would miss "We guarantee 20% returns". I fixed it by allowing up to 30 characters between the two words, after checking the training templates before the first run. [Add one more real instance from your own work, with its diagnosis and fix. Do not invent one.]
