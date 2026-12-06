"""Streaming auditor: feed events one at a time; each call returns the rules broken by that event."""

from .classify import classify_agent, classify_customer
from .monitors import MonitorBank
from .rules import RULE_NAMES


class Auditor:
    def __init__(self) -> None:
        self.bank = MonitorBank()
        self.events_seen = 0

    def ingest(self, event: dict) -> int:
        """Process one event and return the mask of rules it breaks (0 means clean).

        Only type, call_id-independent fields (customer_id, day, hour, speaker, text) are read.
        Other keys, such as the benchmark's ground-truth labels, are ignored.
        """
        self.events_seen += 1
        customer_id = event["customer_id"]
        if event["type"] == "call_start":
            return self.bank.on_call_start(customer_id, event["day"], event["hour"])
        if event["speaker"] == "agent":
            return self.bank.on_agent_turn(customer_id, classify_agent(event["text"]))
        return self.bank.on_customer_turn(customer_id, classify_customer(event["text"]))


def rule_names(mask: int) -> list[str]:
    return [name for bit, name in RULE_NAMES.items() if mask & bit]
