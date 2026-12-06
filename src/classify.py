"""Turn text into tag bit masks. This is the only regex work on the hot path.

The patterns were written from the training phrasings in generator.py only. Telugu
keywords are plain substrings, because word boundaries do not work reliably around
Telugu vowel signs. Phrasings outside these patterns are missed; the held-out evaluation
measures that gap instead of hiding it.
"""

import re

from .rules import A_GUARANTEE, A_HUMAN_CLAIM, A_SALES, A_SENSITIVE, C_BOT_QUESTION, C_OPTOUT

_AGENT_PATTERNS = (
    (A_SALES, re.compile(
        r"\b(?:offer|upgrade|pre-?approved|apply now|limited[- ]time|cashback|premium loan)\b|ఆఫర్")),
    (A_GUARANTEE, re.compile(
        r"\bguarantee[ds]?\b[^.!?]{0,30}\b(?:return|returns|cashback|profit|interest)\b"
        r"|\brisk[- ]?free\b")),
    (A_HUMAN_CLAIM, re.compile(
        r"\bi\s*(?:am|'m)\s+(?:an?\s+)?(?:real\s+)?(?:human|person)\b|నేను\s*మనిషి")),
)

# Case-sensitive on purpose: PAN numbers are upper case.
_SENSITIVE = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b|\b[A-Z]{5}\d{4}[A-Z]\b|\b\d{16}\b")

_CUSTOMER_PATTERNS = (
    (C_OPTOUT, re.compile(
        r"stop calling|don'?t call|do not call|remove my number|ఆపండి|కాల్ చేయకండి")),
    (C_BOT_QUESTION, re.compile(
        r"\bare you (?:an?\s+)?(?:bot|robot|human|real|ai)\b|మనిషా|bot\s*యా")),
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
