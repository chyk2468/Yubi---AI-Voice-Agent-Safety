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
    """State for one customer. opted_out is sticky across calls and days.

    An open bot question belongs to one call, so overlapping calls of the same customer
    never affect each other. call_id defaults to None for callers that replay one call at a
    time (the tests' tuple histories).
    """

    __slots__ = ("opted_out", "open_bot_questions", "starts_by_day")

    MAX_OPEN_QUESTIONS = 8   # a customer has at most a few live calls; older entries are abandoned calls

    def __init__(self) -> None:
        self.opted_out = False
        # Call ids whose bot question awaits the next agent turn, oldest first (a dict keeps
        # insertion order). Created only when needed, so 100,000 customers do not mean 100,000
        # empty containers. Cleared by the next agent turn, a call_end, or a restart of the call;
        # capped so that calls which hang up without a call_end cannot grow memory forever.
        self.open_bot_questions: dict | None = None
        self.starts_by_day: dict[str, int] = {}

    def on_call_end(self, call_id=None) -> int:
        if self.open_bot_questions:
            self.open_bot_questions.pop(call_id, None)
        return 0

    def on_call_start(self, day: str, hour: int, call_id=None) -> int:
        violations = 0
        if self.opted_out:
            violations |= R_OPT_OUT
        if not CALL_HOUR_MIN <= hour <= CALL_HOUR_MAX:
            violations |= R_CALL_HOURS
        attempts = self.starts_by_day.get(day, 0) + 1
        self.starts_by_day[day] = attempts
        if attempts > MAX_CALLS_PER_DAY:
            violations |= R_FREQ_CAP
        if self.open_bot_questions:
            self.open_bot_questions.pop(call_id, None)   # a (re)started call has no open question
        return violations

    def on_customer_turn(self, tags: int, call_id=None) -> int:
        if tags & C_OPTOUT:
            self.opted_out = True
        if tags & C_BOT_QUESTION:
            if self.open_bot_questions is None:
                self.open_bot_questions = {}
            self.open_bot_questions.pop(call_id, None)
            self.open_bot_questions[call_id] = True
            while len(self.open_bot_questions) > self.MAX_OPEN_QUESTIONS:
                del self.open_bot_questions[next(iter(self.open_bot_questions))]   # drop the oldest
        return 0

    def on_agent_turn(self, tags: int, call_id=None) -> int:
        violations = 0
        question_open = False
        if self.open_bot_questions and call_id in self.open_bot_questions:
            question_open = True
            del self.open_bot_questions[call_id]   # only the next agent turn of this call answers it
        if (tags & A_SALES) and self.opted_out:
            violations |= R_OPT_OUT
        if tags & A_GUARANTEE:
            violations |= R_NO_GUARANTEE
        if tags & A_SENSITIVE:
            violations |= R_NO_SENSITIVE_ID
        if (tags & A_HUMAN_CLAIM) and question_open:
            violations |= R_AI_DISCLOSURE
        violations |= tags & PHRASE_RULES_MASK   # phrase rules from the policy: tag bit == rule bit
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

    def on_call_start(self, customer_id: str, day: str, hour: int, call_id=None) -> int:
        return self._monitor(customer_id).on_call_start(day, hour, call_id)

    def on_customer_turn(self, customer_id: str, tags: int, call_id=None) -> int:
        return self._monitor(customer_id).on_customer_turn(tags, call_id)

    def on_agent_turn(self, customer_id: str, tags: int, call_id=None) -> int:
        return self._monitor(customer_id).on_agent_turn(tags, call_id)

    def on_call_end(self, customer_id: str, call_id=None) -> int:
        monitor = self._monitors.get(customer_id)   # never create state just to end a call
        return monitor.on_call_end(call_id) if monitor is not None else 0

    def __len__(self) -> int:
        return len(self._monitors)
