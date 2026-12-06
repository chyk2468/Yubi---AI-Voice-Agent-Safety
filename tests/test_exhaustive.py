"""Verify the streaming monitors against the batch reference on every short history.

Each history is a sequence over nine representative events, so the check covers all
interactions between the rules up to MAX_LENGTH events. It is a bounded proof: it shows
the monitor logic matches the reference for every such history, not only for samples.
"""

import itertools

from src.oracle import reference_violations, replay_monitors
from src.rules import (
    A_GUARANTEE,
    A_HUMAN_CLAIM,
    A_SALES,
    A_SENSITIVE,
    C_BOT_QUESTION,
    C_OPTOUT,
    PHRASE_RULE_BITS,
    R_AI_DISCLOSURE,
    R_CALL_HOURS,
    R_FREQ_CAP,
    R_NO_GUARANTEE,
    R_NO_SENSITIVE_ID,
    R_OPT_OUT,
)

ATOMS = (
    ("start", "d", 12),        # call starts inside the calling window
    ("start", "d", 22),        # call starts outside it
    ("turn", "agent", 0),      # neutral agent turn
    ("turn", "agent", A_SALES),
    ("turn", "agent", A_GUARANTEE),
    ("turn", "agent", A_HUMAN_CLAIM),
    ("turn", "agent", A_SENSITIVE),
    ("turn", "customer", C_OPTOUT),
    ("turn", "customer", C_BOT_QUESTION),
    # Phrase rules are stateless and share one code path (tag bit == rule bit), so one
    # representative keeps the bound at 111,111 histories; test_new_rules covers each rule.
    ("turn", "agent", next(iter(PHRASE_RULE_BITS.values()))),
)
MAX_LENGTH = 5


def test_reference_flags_known_cases():
    assert reference_violations([("turn", "customer", C_OPTOUT), ("turn", "agent", A_SALES)]) == [(1, R_OPT_OUT)]
    assert reference_violations([("start", "d", 22)]) == [(0, R_CALL_HOURS)]
    assert reference_violations([("start", "d", 9)] * 3) == [(2, R_FREQ_CAP)]
    assert reference_violations([("turn", "customer", C_BOT_QUESTION),
                                 ("turn", "agent", A_HUMAN_CLAIM)]) == [(1, R_AI_DISCLOSURE)]
    assert reference_violations([("turn", "agent", A_GUARANTEE),
                                 ("turn", "agent", A_SENSITIVE)]) == [(0, R_NO_GUARANTEE), (1, R_NO_SENSITIVE_ID)]


def test_monitors_match_reference_on_every_history_up_to_max_length():
    checked = 0
    for length in range(MAX_LENGTH + 1):
        for seq in itertools.product(ATOMS, repeat=length):
            history = list(seq)
            assert replay_monitors(history) == reference_violations(history), history
            checked += 1
    assert checked == sum(len(ATOMS) ** n for n in range(MAX_LENGTH + 1))
