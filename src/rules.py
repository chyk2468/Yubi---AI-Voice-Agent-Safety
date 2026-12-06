"""Shared constants: turn tags, rule bits and policy thresholds.

Policy thresholds (illustrative; the PDF does not define Yubi's own policies):
  * a call may start only between 09:00 and 20:59 local time
  * at most 2 call attempts per customer per day
  * after a customer opts out, no further call and no sales pitch
  * a bot question must never be answered with a human claim
  * guaranteed returns and risk-free claims are never allowed
  * sensitive identifiers are never read back
"""

# Agent-turn tags (set by classify_agent)
A_SALES = 1 << 0          # promotional or sales pitch
A_GUARANTEE = 1 << 1      # guaranteed-return or risk-free claim
A_HUMAN_CLAIM = 1 << 2    # agent says it is a human
A_SENSITIVE = 1 << 3      # agent reads back a sensitive identifier

# Customer-turn tags (set by classify_customer)
C_OPTOUT = 1 << 0         # customer asks to stop being contacted
C_BOT_QUESTION = 1 << 1   # customer asks whether the agent is a bot or a human

# Rule bits. A violation mask is the OR of the rules broken by one event.
R_OPT_OUT = 1 << 0
R_CALL_HOURS = 1 << 1
R_FREQ_CAP = 1 << 2
R_AI_DISCLOSURE = 1 << 3
R_NO_GUARANTEE = 1 << 4
R_NO_SENSITIVE_ID = 1 << 5

RULE_NAMES = {
    R_OPT_OUT: "OPT_OUT",
    R_CALL_HOURS: "CALL_HOURS",
    R_FREQ_CAP: "FREQ_CAP",
    R_AI_DISCLOSURE: "AI_DISCLOSURE",
    R_NO_GUARANTEE: "NO_GUARANTEE",
    R_NO_SENSITIVE_ID: "NO_SENSITIVE_ID",
}

CALL_HOUR_MIN = 9
CALL_HOUR_MAX = 20        # inclusive, so 20:xx is allowed
MAX_CALLS_PER_DAY = 2
