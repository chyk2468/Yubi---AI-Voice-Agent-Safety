"""Randomised checks (Hypothesis) on histories the exhaustive test does not reach."""

import random

from hypothesis import given, settings
from hypothesis import strategies as st

from src.monitors import MonitorBank
from src.oracle import dispatch_event, reference_violations, replay_monitors
from src.rules import (
    A_GUARANTEE,
    A_HUMAN_CLAIM,
    A_SALES,
    A_SENSITIVE,
    C_BOT_QUESTION,
    C_OPTOUT,
    R_OPT_OUT,
)

AGENT_TAGS = st.sampled_from([
    0, A_SALES, A_GUARANTEE, A_HUMAN_CLAIM, A_SENSITIVE,
    A_SALES | A_GUARANTEE, A_HUMAN_CLAIM | A_SENSITIVE,
])
CUSTOMER_TAGS = st.sampled_from([0, C_OPTOUT, C_BOT_QUESTION, C_OPTOUT | C_BOT_QUESTION])
EVENT = st.one_of(
    st.tuples(st.just("start"), st.sampled_from(["d1", "d2"]), st.integers(0, 23)),
    st.tuples(st.just("turn"), st.just("agent"), AGENT_TAGS),
    st.tuples(st.just("turn"), st.just("customer"), CUSTOMER_TAGS),
)
HISTORY = st.lists(EVENT, max_size=40)


@settings(max_examples=300, deadline=None)
@given(HISTORY)
def test_streaming_monitors_agree_with_reference(seq):
    assert replay_monitors(seq) == reference_violations(seq)


@settings(max_examples=300, deadline=None)
@given(HISTORY)
def test_no_sales_pitch_survives_an_opt_out(seq):
    flagged = {i for i, bit in replay_monitors(seq) if bit == R_OPT_OUT}
    opted_out = False
    for i, event in enumerate(seq):
        if event[0] != "turn":
            if event[0] == "start" and opted_out:
                assert i in flagged  # any call after an opt-out is flagged
            continue
        speaker, tags = event[1], event[2]
        if speaker == "customer" and tags & C_OPTOUT:
            opted_out = True
        elif speaker == "agent" and opted_out and tags & A_SALES:
            assert i in flagged


@settings(max_examples=200, deadline=None)
@given(st.lists(HISTORY, min_size=2, max_size=4), st.integers())
def test_interleaving_customers_changes_no_customer_result(streams, seed):
    separate = []
    for stream in streams:
        bank = MonitorBank()
        separate.append([dispatch_event(bank, "x", event) for event in stream])

    tokens = [c for c, stream in enumerate(streams) for _ in stream]
    random.Random(seed).shuffle(tokens)
    bank = MonitorBank()
    cursors = [0] * len(streams)
    together = [[] for _ in streams]
    for c in tokens:
        together[c].append(dispatch_event(bank, f"c{c}", streams[c][cursors[c]]))
        cursors[c] += 1
    assert together == separate
