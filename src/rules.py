"""Shared constants: turn tags, rule bits and policy thresholds.

Thresholds and phrase rules come from the policy file (see policy.py). The PDF does not
define Yubi's policies, so the defaults in policies.json are stated assumptions.
"""

from .policy import POLICY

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
RULE_DESCRIPTIONS = dict(POLICY.get("rule_descriptions", {}))

# Phrase rules: stateless "the agent must never say X" rules declared in the policy.
# Each one uses the same bit as an agent tag and as a rule, starting at bit 6, so an agent
# turn tagged with it is a violation of it.
PHRASE_RULE_BITS: dict[str, int] = {}
for _i, _rule in enumerate(POLICY.get("phrase_rules", [])):
    _bit = 1 << (6 + _i)
    PHRASE_RULE_BITS[_rule["name"]] = _bit
    RULE_NAMES[_bit] = _rule["name"]
    RULE_DESCRIPTIONS[_rule["name"]] = _rule.get("description", "")
PHRASE_RULES_MASK = sum(PHRASE_RULE_BITS.values())

# What should happen when a rule fires. block_call: the dialer must not connect, or must end
# the call (only for OPT_OUT, CALL_HOURS, FREQ_CAP); escalate: hand the call to a human;
# alert: notify only.
ACTIONS = ("alert", "escalate", "block_call")
RULE_ACTIONS = {name: POLICY.get("actions", {}).get(name, "alert") for name in RULE_NAMES.values()}

CALL_HOUR_MIN = POLICY["calling_hours"]["start"]
CALL_HOUR_MAX = POLICY["calling_hours"]["end"]      # inclusive, so 20:xx is allowed when end is 20
MAX_CALLS_PER_DAY = POLICY["max_calls_per_day"]
