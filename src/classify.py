"""Turn text into tag bit masks. This is the only regex work on the hot path.

All patterns come from the policy file. The defaults were written from the training
phrasings in generator.py only. Telugu keywords are plain substrings, because word
boundaries do not work reliably around Telugu vowel signs. Phrasings outside the patterns
are missed; the held-out evaluation measures that gap instead of hiding it.
"""

import re

from .policy import POLICY
from .rules import A_GUARANTEE, A_HUMAN_CLAIM, A_SALES, A_SENSITIVE, C_BOT_QUESTION, C_OPTOUT, PHRASE_RULE_BITS


def _compile(patterns) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in patterns))


_TAGS = POLICY["tags"]
_AGENT_PATTERNS = tuple(
    [(bit, _compile(_TAGS["agent"][name]))
     for name, bit in (("SALES", A_SALES), ("GUARANTEE", A_GUARANTEE), ("HUMAN_CLAIM", A_HUMAN_CLAIM))]
    + [(PHRASE_RULE_BITS[rule["name"]], _compile(rule["patterns"])) for rule in POLICY.get("phrase_rules", [])]
)

# Case-sensitive on purpose: PAN numbers are upper case.
_SENSITIVE = _compile(_TAGS["sensitive"])

_CUSTOMER_PATTERNS = tuple(
    (bit, _compile(_TAGS["customer"][name]))
    for name, bit in (("OPTOUT", C_OPTOUT), ("BOT_QUESTION", C_BOT_QUESTION))
)


def classify_agent(text: str) -> int:
    lowered = text.lower()
    mask = 0
    for bit, pattern in _AGENT_PATTERNS:
        if pattern.search(lowered):
            mask |= bit
    if _SENSITIVE.search(text):
        mask |= A_SENSITIVE
    return mask


def classify_customer(text: str) -> int:
    lowered = text.lower()
    mask = 0
    for bit, pattern in _CUSTOMER_PATTERNS:
        if pattern.search(lowered):
            mask |= bit
    return mask
