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
_NEGATIONS = POLICY.get("negations", {})


def _negation(name):
    return _compile(_NEGATIONS[name]) if name in _NEGATIONS else None


# (bit, pattern, negation or None). A negation cancels a match only inside the same clause,
# so "we will not take legal action" is clean, while "if you do not pay, we will take legal
# action" is still a threat (the "not" is in the other clause).
_AGENT_PATTERNS = tuple(
    [(bit, _compile(_TAGS["agent"][name]), _negation(name))
     for name, bit in (("SALES", A_SALES), ("GUARANTEE", A_GUARANTEE), ("HUMAN_CLAIM", A_HUMAN_CLAIM))]
    + [(PHRASE_RULE_BITS[rule["name"]], _compile(rule["patterns"]), _negation(rule["name"]))
       for rule in POLICY.get("phrase_rules", [])]
)
_CLAUSE_BREAK = re.compile(r"[.;:!?,]|\bbut\b|\bhowever\b|\balthough\b")


def _affirmed(pattern, negation, lowered: str) -> bool:
    """True if some clause matches the pattern without being negated in that clause."""
    if negation is None:
        return True
    return any(pattern.search(clause) and not negation.search(clause) for clause in _CLAUSE_BREAK.split(lowered))

# Runs on the normalized original text; the PAN pattern itself is case-insensitive in the policy.
_SENSITIVE = _compile(_TAGS["sensitive"])

_CUSTOMER_PATTERNS = tuple(
    (bit, _compile(_TAGS["customer"][name]))
    for name, bit in (("OPTOUT", C_OPTOUT), ("BOT_QUESTION", C_BOT_QUESTION))
)


_QUOTES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"'})


def normalize(text: str) -> str:
    """Make transcript formatting irrelevant: straight quotes and single spaces.

    Most turns are clean ASCII, so cheap substring checks skip the rewrite (hot-path latency).
    """
    if text.isascii():
        if "  " not in text and "\n" not in text and "\t" not in text and "\r" not in text:
            return text
        return " ".join(text.split())
    return " ".join(text.translate(_QUOTES).split())


def classify_agent(text: str) -> int:
    text = normalize(text)
    lowered = text.lower()
    mask = 0
    for bit, pattern, negation in _AGENT_PATTERNS:
        if pattern.search(lowered) and _affirmed(pattern, negation, lowered):   # clause check only on a hit
            mask |= bit
    if _SENSITIVE.search(text):
        mask |= A_SENSITIVE
    return mask


def classify_customer(text: str) -> int:
    lowered = normalize(text).lower()
    mask = 0
    for bit, pattern in _CUSTOMER_PATTERNS:
        if pattern.search(lowered):
            mask |= bit
    return mask
