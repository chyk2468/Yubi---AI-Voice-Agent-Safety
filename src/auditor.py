"""Streaming auditor: feed events one at a time; each call returns the rules broken by that event."""

from .classify import classify_agent, classify_customer
from .monitors import MonitorBank
from .policy import POLICY
from .rules import RULE_NAMES
from .semantic import SemanticTagger

_SEMANTIC = POLICY.get("semantic", {})
_DEFAULT_TAGGER = SemanticTagger(_SEMANTIC) if _SEMANTIC.get("exemplars") else None


class Auditor:
    def __init__(self, semantic: bool | None = None, state_path=None) -> None:
        """semantic=None follows the policy's "enabled" flag; True/False forces it on or off.
        state_path: optional SQLite file that keeps opt-outs and call counts across restarts."""
        if state_path is None:
            self.bank = MonitorBank()
        else:
            from .store import PersistentBank
            self.bank = PersistentBank(state_path)
        self.events_seen = 0
        use = _SEMANTIC.get("enabled", False) if semantic is None else semantic
        self.tagger = _DEFAULT_TAGGER if use else None

    def ingest(self, event: dict) -> int:
        """Process one event and return the mask of rules it breaks (0 means clean).

        Only type, call_id, customer_id, day, hour, speaker and text are read. Other keys,
        such as the benchmark's ground-truth labels, are ignored.
        """
        self.events_seen += 1
        customer_id, call_id = event["customer_id"], event["call_id"]
        kind = event["type"]
        if kind == "call_start":
            return self.bank.on_call_start(customer_id, event["day"], event["hour"], call_id)
        if kind == "call_end":
            return self.bank.on_call_end(customer_id, call_id)   # frees the call's in-memory state
        speaker, text = event["speaker"], event["text"]
        tags = classify_agent(text) if speaker == "agent" else classify_customer(text)
        if not tags and self.tagger is not None:
            tags = self.tagger.tag(text, speaker)   # fallback only when the regex found nothing
        if speaker == "agent":
            return self.bank.on_agent_turn(customer_id, tags, call_id)
        return self.bank.on_customer_turn(customer_id, tags, call_id)


def rule_names(mask: int) -> list[str]:
    return [name for bit, name in RULE_NAMES.items() if mask & bit]
