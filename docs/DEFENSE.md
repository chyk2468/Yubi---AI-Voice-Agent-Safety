# Defense notes: likely panel questions

Short answers, each pointing to the code that backs it.

**1. Why deterministic regular expressions instead of an LLM judge?**
A compliance verdict has to be repeatable, explainable and fast. The same input always gives the same flag, every flag shows the exact words that triggered it, and an event takes microseconds. An LLM can give different answers to the same input and is slow. The rules are checked exhaustively against an independent reference (`tests/test_exhaustive.py`). An LLM or learned model can still help by proposing tags, with the rules keeping the final verdict. I tried a simple version of this (trigram nearest-exemplar, `src/semantic.py`), measured it on unseen data, found 1,237 false alarms, and switched it off.

**2. How does an opt-out survive a server restart?**
With `--state`, `src/store.py` writes each opt-out and each call attempt to SQLite as soon as it happens (write-through, WAL mode). On restart, a customer's state is reloaded on their first event. `test_opt_out_survives_a_restart` checks this, and I checked it by hand by stopping and restarting the live server.

**3. How would you handle 1 million calls a day?**
That is about 12 calls, or 51 events, per second on average. This is a projection, not a measured production test. The measured HTTP service handles about 1,050 events/s with one event per request and SQLite on, and about 20,500/s in batches of 60. Beyond one process, I would shard by customer ID hash so each customer's events stay in order on one shard, keep one lock per shard, and move the opt-out list to a shared store such as Postgres or Redis.

**4. What happens when two calls from the same customer overlap?**
Opt-outs and the daily count are per customer, which is correct because they are customer facts. The open "are you a bot?" question is tracked per call ID, so a question in call B cannot affect call A. `test_bot_question_in_one_call_does_not_leak_into_another` and `test_new_call_does_not_clear_open_question_of_another_call` check both directions.

**5. How do you prevent false positives?**
- Narrow, word-boundary patterns.
- Clause-level negation, so "we will not take legal action" and "we cannot guarantee returns" are clean.
- 22 tests with tricky clean or negated sentences (`tests/test_classify.py`, `tests/test_edge_cases.py`, `tests/test_review_fixes.py`).
- Zero false alarms on all four synthetic evaluation sets.
- Rules that cover meaning (a human claim) only fire in context, for example right after a bot question.

**6. Why did the trigram model raise 1,237 false threat alarms?**
Character trigrams measure spelling overlap, not meaning. "Understood, **we will** not call you again" shares many trigrams with "**we will** inform the police". I chose its threshold without looking at the test set (leave-one-out on the exemplars only), then measured it once on untouched data. It failed, so I turned it off instead of tuning it on the test data.

**7. How would you integrate with a real telephony system?**
The auditor detects and recommends; it does not control calls. The integration would be:
1. The dialer asks the auditor before dialing (call start). On `block_call` it does not connect.
2. Speech-to-text streams each finished utterance as a `turn` event.
3. On `escalate`, the call is handed to a human or flagged for review.
4. On hang-up, the system sends `call_end`.
The HTTP API already takes these events. What's missing is the connection to a real speech-to-text and dialer stack.

**8. How do you prove the streaming monitors are correct?**
`src/oracle.py` restates every rule as a function of the whole history, with no incremental state. `tests/test_exhaustive.py` checks that the monitors and the oracle agree on every possible history of up to five events: 111,111 sequences over 10 representative events. Hypothesis then checks 800 random longer histories. This is a bounded proof of the state machines; the text classifier is tested separately.

**9. What if an agent uses indirect language the regex cannot detect?**
It is missed. For example, "things could get unpleasant for your family" is a documented miss and is kept as a test. The fixes: add patterns as new wording shows up in real transcripts, and add a learned model that proposes tags for human review. Every change is measured on a test set that was never used to write the patterns.

**10. How would this work across multiple servers?**
- Shard events by customer ID hash, so all of a customer's events go to one shard, in order.
- Each shard runs its own auditor and lock.
- Opt-outs and daily counts move from SQLite to a shared database.
- Flags go to a queue for the dialer and the review dashboard.
The interleaving property test is why sharding by customer is safe: customers never affect each other.

## Precise numbers to quote
- Core engine on parsed, in-memory events: p50 about 9 µs, p99 about 23 µs, about 118,000 events/s.
- HTTP, one event per request: p50 0.75 ms (0.88 ms with SQLite), about 1,050–1,260 events/s.
- HTTP, batches of 60 with SQLite: about 20,500 events/s.
- 10× load (51 events/s) is a projection, not a measured production test.
- Concurrency tests prove customer-state isolation, not parallel throughput: one lock serialises auditing.
