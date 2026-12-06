**Problem Number & Title:** Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** [Your full name]
**Institution & Roll Identifier:** [College name | Roll number]
**GitHub Repository Link:** [Repository URL]
**Target Commit Hash:** [Commit SHA]

## 1. Problem Definition
Voice agents make about 100,000 calls a day, and every call must satisfy policy and safety rules. The PDF lists no policies, so I defined seven as stated assumptions.

## 2. Solution Approach with Use Case
1. Events arrive as a stream (call starts, speaker turns) or from a recorded JSONL file.
2. Regular expressions from the policy tag each turn.
3. A per-customer monitor reports the rules that event breaks.
4. Each flag is logged immediately with evidence, reason and latency.

*Use case:* a customer says "stop calling me" on Monday. A pitch later in that call is flagged on that turn, and a Tuesday call is flagged OPT_OUT at its start.

*Trade-off:* rules give proof and speed but catch only phrasings they were written for. An LLM judge is slower and not repeatable, so rules stay the verdict.

## 3. User Interface Design
`out/dashboard.html` (offline): metric tiles, per-rule results, and a replay of flags with evidence.

## 4. System Architecture and Technical Approach
*Formulation.* A customer's history is a sequence of events; each rule is a finite-state monitor over it. State per customer: `opted_out` (sticky), `bot_question_open`, daily call counts.

*Policy-as-code.* Thresholds, patterns and phrase rules live in `policies.json`. A new "never say X" rule is one JSON entry, with no code change; NO_THREATS was added this way.

*Choices.* Dictionaries keyed by customer, bit masks, constant work per event, standard library only. Average load is about 5 events per second.

## 5. Invariants, Concurrency and Edge Conditions
Invariants: no call or pitch after an opt-out; calls only 09:00–20:59; at most two attempts per customer per day; no human claim right after a bot question; no guaranteed-return claim; no sensitive identifier read back; no threats.

Verification: an independent batch reference restates each rule. Monitors match it on all 111,111 histories of up to five events (exhaustive, bounded) and on 800 random Hypothesis cases. Interleaving customers never changes results. Git hooks enforce the challenge rules on every commit.

Edge cases (102 tests): hour boundaries; opt-out across days; overlapping calls; curly quotes and spacing; lowercase PAN; bad inputs rejected clearly.

## 6. Empirical Benchmarks
Windows 10, CPython 3.11.9, one process, seeded synthetic data. In-distribution: 100,001 calls, 446,062 events, 18,518 violations. Dev and fresh test sets: about 20,000 calls each.

| Rule | In-distribution | Fresh test, regex | Fresh test, + semantic |
|---|---|---|---|
| OPT_OUT | 1.00 | 0.00 | 0.00 |
| CALL_HOURS | 1.00 | 1.00 | 1.00 |
| FREQ_CAP | 1.00 | 1.00 | 1.00 |
| AI_DISCLOSURE | 1.00 | 0.00 | 0.00 |
| NO_GUARANTEE | 1.00 | 0.00 | 0.00 |
| NO_SENSITIVE_ID | 1.00 | 0.49 | 0.49 |
| NO_THREATS | 1.00 | 0.00 | 1.00 (1,237 false alarms) |

Values are recall. Regex-only false alarms: zero everywhere. In-distribution only checks the pipeline, since patterns came from those templates. The fresh set was written before tuning and never used for exemplars or thresholds.

*Semantic experiment:* a character-trigram nearest-exemplar fallback (threshold chosen by leave-one-out on exemplars) added no recall for four text rules and matched "we will not call you again" to threats. It is off by default.

Latency per event: p50 4.5 µs, p99 10.0 µs, p99.9 23.1 µs; maximum 1.0 ms. Every true positive was flagged on its violating event. Throughput: 245,101 events per second; 100,000 calls in 2.6 s; full command about 6 s.

Not measured: live speech-to-text input, network I/O, Docker build (engine not running).

## 7. Trade-off Analysis and Scalability Limits
- Text recall is the weak point. Trigram similarity is surface-level; a learned sentence model could propose tags while rules still decide, measured on fresh data first.
- At 10× (1,000,000 calls a day): about 51 events per second, well within one core. Bottlenecks would be JSON parsing, I/O and regex on long transcripts; partitioning by customer hash keeps per-customer order.
- Opt-outs and daily counts live in memory; production needs a persistent store.

## 8. AI Assistance Audit Log
- AI tools: Claude (Anthropic) through Claude Code, for code, tests and this write-up. [Add any other tools you used.]
- Flawed output 1: Claude's first guarantee pattern required "guarantee" directly before "returns", missing "We guarantee 20% returns"; fixed with a bounded gap.
- Flawed output 2: Claude proposed a trigram semantic layer to fix recall. The untouched test set showed no gain and 1,237 false alarms, so it was disabled rather than retuned on test data.
- [Add any instance from your own work. Do not invent one.]
