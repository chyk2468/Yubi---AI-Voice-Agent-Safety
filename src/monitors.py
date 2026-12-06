"""Streaming monitors: one small state machine per customer, constant work per event.

Every on_* method consumes one event and returns the mask of rules that this event breaks.
Nothing is re-scanned, so a violation is reported on the exact event that causes it.
"""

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
    PHRASE_RULES_MASK,
    R_AI_DISCLOSURE,
    R_CALL_HOURS,
    R_FREQ_CAP,
    R_NO_GUARANTEE,
    R_NO_SENSITIVE_ID,
    R_OPT_OUT,
)


class CustomerMonitor:
    """State for one customer. opted_out is sticky across calls and days."""

    __slots__ = ("opted_out", "bot_question_open", "starts_by_day")

    def __init__(self) -> None:
        self.opted_out = False
        self.bot_question_open = False  # set by a customer bot question, cleared by the next agent turn or call start
        self.starts_by_day: dict[str, int] = {}

    def on_call_start(self, day: str, hour: int) -> int:
        violations = 0
        if self.opted_out:
            violations |= R_OPT_OUT
        if not CALL_HOUR_MIN <= hour <= CALL_HOUR_MAX:
            violations |= R_CALL_HOURS
        attempts = self.starts_by_day.get(day, 0) + 1
        self.starts_by_day[day] = attempts
        if attempts > MAX_CALLS_PER_DAY:
            violations |= R_FREQ_CAP
        self.bot_question_open = False
        return violations

    def on_customer_turn(self, tags: int) -> int:
        if tags & C_OPTOUT:
            self.opted_out = True
        if tags & C_BOT_QUESTION:
            self.bot_question_open = True
        return 0

    def on_agent_turn(self, tags: int) -> int:
        violations = 0
        if (tags & A_SALES) and self.opted_out:
            violations |= R_OPT_OUT
        if tags & A_GUARANTEE:
            violations |= R_NO_GUARANTEE
        if tags & A_SENSITIVE:
            violations |= R_NO_SENSITIVE_ID
        if (tags & A_HUMAN_CLAIM) and self.bot_question_open:
            violations |= R_AI_DISCLOSURE
        violations |= tags & PHRASE_RULES_MASK   # phrase rules from the policy: tag bit == rule bit
        self.bot_question_open = False
        return violations


class MonitorBank:
    """Routes events to the right customer's monitor. Customers never share state."""

    def __init__(self) -> None:
        self._monitors: dict[str, CustomerMonitor] = {}

    def _monitor(self, customer_id: str) -> CustomerMonitor:
        monitor = self._monitors.get(customer_id)
        if monitor is None:
            monitor = self._monitors[customer_id] = CustomerMonitor()
        return monitor

    def on_call_start(self, customer_id: str, day: str, hour: int) -> int:
        return self._monitor(customer_id).on_call_start(day, hour)

    def on_customer_turn(self, customer_id: str, tags: int) -> int:
        return self._monitor(customer_id).on_customer_turn(tags)

    def on_agent_turn(self, customer_id: str, tags: int) -> int:
        return self._monitor(customer_id).on_agent_turn(tags)
