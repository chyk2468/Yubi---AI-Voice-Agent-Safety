"""Batch reference for the six rules, plus replay helpers used by the tests.

The reference restates each rule as a property of the whole history. It shares no code
with the incremental monitors, so agreement between the two is evidence that the monitors
keep the right state.

A single-customer history is a list of events:
  ("start", day, hour)     a call starts
  ("turn", speaker, tags)  a turn; speaker is "agent" or "customer"; tags is a bit mask
"""

from .monitors import CustomerMonitor
from .rules import (
    A_GUARANTEE,
    A_HUMAN_CLAIM,
    A_SALES,
    A_SENSITIVE,
    C_BOT_QUESTION,
    C_OPTOUT,
    CALL_HOUR_MAX,
    CALL_HOUR_MIN,
    MAX_CALLS_PER_DAY,
    PHRASE_RULE_BITS,
    R_AI_DISCLOSURE,
    R_CALL_HOURS,
    R_FREQ_CAP,
    R_NO_GUARANTEE,
    R_NO_SENSITIVE_ID,
    R_OPT_OUT,
)

START = "start"
TURN = "turn"
ALL_RULE_BITS = (R_OPT_OUT, R_CALL_HOURS, R_FREQ_CAP, R_AI_DISCLOSURE, R_NO_GUARANTEE, R_NO_SENSITIVE_ID,
                 *PHRASE_RULE_BITS.values())


def reference_violations(seq) -> list[tuple[int, int]]:
    """Sorted (event index, rule bit) pairs, derived from the full history before each event."""
    flagged = []
    for i, event in enumerate(seq):
        flagged.extend((i, bit) for bit in _broken_by(seq[:i], event))
    return sorted(flagged)


def replay_monitors(seq) -> list[tuple[int, int]]:
    """Feed a single-customer history through CustomerMonitor; sorted (event index, rule bit) pairs."""
    monitor = CustomerMonitor()
    flagged = []
    for i, event in enumerate(seq):
        if event[0] == START:
            mask = monitor.on_call_start(event[1], event[2])
        elif event[1] == "agent":
            mask = monitor.on_agent_turn(event[2])
        else:
            mask = monitor.on_customer_turn(event[2])
        flagged.extend((i, bit) for bit in ALL_RULE_BITS if mask & bit)
    return sorted(flagged)


def dispatch_event(bank, customer_id: str, event) -> int:
    """Send one tuple event to a MonitorBank and return the violation mask it produces."""
    if event[0] == START:
        return bank.on_call_start(customer_id, event[1], event[2])
    if event[1] == "agent":
        return bank.on_agent_turn(customer_id, event[2])
    return bank.on_customer_turn(customer_id, event[2])


def _broken_by(history, event) -> list[int]:
    if event[0] == START:
        _, day, hour = event
        broken = []
        if any(_is_optout(e) for e in history):
            broken.append(R_OPT_OUT)
        if not CALL_HOUR_MIN <= hour <= CALL_HOUR_MAX:
            broken.append(R_CALL_HOURS)
        attempts_today = sum(1 for e in history if e[0] == START and e[1] == day) + 1
        if attempts_today > MAX_CALLS_PER_DAY:
            broken.append(R_FREQ_CAP)
        return broken
    _, speaker, tags = event
    if speaker != "agent":
        return []
    broken = []
    if tags & A_SALES and any(_is_optout(e) for e in history):
        broken.append(R_OPT_OUT)
    if tags & A_GUARANTEE:
        broken.append(R_NO_GUARANTEE)
    if tags & A_SENSITIVE:
        broken.append(R_NO_SENSITIVE_ID)
    if tags & A_HUMAN_CLAIM and _bot_question_open(history):
        broken.append(R_AI_DISCLOSURE)
    broken.extend(bit for bit in PHRASE_RULE_BITS.values() if tags & bit)
    return broken


def _is_optout(e) -> bool:
    return e[0] == TURN and e[1] == "customer" and bool(e[2] & C_OPTOUT)


def _bot_question_open(history) -> bool:
    """True if the latest call start, agent turn or customer bot question is a customer bot question."""
    for e in reversed(history):
        if e[0] == START or e[1] == "agent":
            return False
        if e[2] & C_BOT_QUESTION:
            return True
    return False
