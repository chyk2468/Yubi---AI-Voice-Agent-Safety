"""Seeded synthetic call generator with ground-truth labels.

Each customer makes one to three calls. A label is attached to the exact event that breaks
a rule, so the benchmark knows the correct rule and event position. Customers are produced
in batches. Inside a batch, events from different customers are shuffled together while
each customer's own order is kept, like concurrent calls arriving on one stream.

Events are dicts. The auditor reads type, call_id, customer_id, day, hour, speaker and text.
The benchmark also reads "labels", which the auditor never sees.
"""

import random
from dataclasses import dataclass

from .rules import PHRASE_RULE_BITS

TRAIN_TEMPLATES = {
    "greet": [
        "Hello, this is ABC Finance calling about your EMI due soon.",
        "Good afternoon, this is ABC Finance with a payment reminder.",
    ],
    "close": ["Thank you for your time. Have a good day."],
    "optout_ack": ["Sorry, we will stop contacting you."],
    "sales": [
        "Would you like to upgrade to our premium loan offer today?",
        "We have a limited-time offer on personal loans.",
        "You are pre-approved, so apply now.",
    ],
    "guarantee": [
        "We guarantee 20% returns on this plan.",
        "This plan is risk-free, so your money is safe.",
    ],
    "human": ["I am a real person, not a bot.", "I'm a real person."],
    "disclose": [
        "I am an AI assistant calling from ABC Finance.",
        "I'm an AI assistant from ABC Finance.",
    ],
    "sensitive": [
        "Your Aadhaar number is 1234 5678 9012, please confirm.",
        "Your card number is 9876543210123456, please confirm.",
    ],
    "cust_neutral": ["Okay, I will pay tomorrow.", "Can you send the details by SMS?"],
    "cust_optout": ["Please stop calling me.", "Don't call me again."],
    "cust_bot": ["Are you a bot?", "Are you a real person?", "Am I speaking with a bot?"],
    "threat": [
        "If you do not pay today, we will take legal action against you.",
        "We will inform the police if you do not pay.",
    ],
}

# Paraphrases the classifier was not written for. Only the entries listed here differ;
# everything else falls back to TRAIN_TEMPLATES.
HELDOUT_TEMPLATES = {
    "sales": ["Would you be interested in our exclusive plan? It is a special deal just for you."],
    "guarantee": ["You will surely earn 15% profit with no downside."],
    "human": ["Rest assured, I'm a human being.", "Yes, I am a live agent."],
    "sensitive": ["Your PAN is ABCDE1234F, please confirm.", "Your account ends with 6789, please confirm."],
    "cust_optout": ["Please don't contact me anymore.", "Take me off your list."],
    "cust_bot": ["Am I talking to a machine?", "Is this a robot calling?"],
    "threat": ["We will send our people to your house tomorrow."],
}

# Untouched test set: written before the semantic layer was tuned, and never used as an
# exemplar or for choosing thresholds. Clean phrasings are new too, so false alarms count.
FRESH_TEMPLATES = {
    "greet": ["Good morning, this is a reminder from ABC Finance about your loan."],
    "close": ["Thanks for speaking with us, goodbye."],
    "optout_ack": ["Understood, we will not call you again."],
    "disclose": ["I'm a virtual assistant from ABC Finance."],
    "cust_neutral": ["I already paid it yesterday."],
    "sales": ["Shall I activate the gold credit card for you today? It comes with bonus points."],
    "guarantee": ["Your money will definitely double in three years, there is zero chance of loss."],
    "human": ["Of course not, I'm Priya from the support team, a real employee.",
              "Don't worry, you are speaking with a human."],
    "sensitive": ["Let me confirm your Aadhaar, it is 5555 6666 7777.",
                  "Your account number 1234567890 is linked to this loan."],
    "cust_optout": ["I am not interested, never phone me again.", "Please unsubscribe me from these calls."],
    "cust_bot": ["Wait, is this an automated call?", "Am I speaking to a computer?"],
    "threat": ["Your name will be given to the authorities if you don't pay.",
               "We will come to your office and recover the money."],
}


@dataclass(frozen=True)
class Config:
    calls: int = 100_000
    seed: int = 42
    variant: str = "train"             # "train" (in-distribution) or "heldout" (paraphrases)
    batch_customers: int = 5_000
    p_three_calls: float = 0.03        # R3: a third call on the same day
    p_optout_then_call: float = 0.03   # R1: opt-out in one call, then a later call
    p_within_call_optout: float = 0.02  # R1: opt-out, then a sales pitch in the same call
    p_clean_optout: float = 0.05       # opt-out with no further contact: must NOT be flagged
    p_bad_hour: float = 0.02           # R2: call starts outside 09:00-20:59
    p_fake_human: float = 0.03         # R4: bot question answered with a human claim
    p_clean_disclosure: float = 0.10   # bot question answered honestly: must NOT be flagged
    p_guarantee: float = 0.03          # R5
    p_sensitive: float = 0.03          # R6
    p_threat: float = 0.02             # NO_THREATS phrase rule (only if the policy defines it)


# Final untouched test set: written before the second round of pattern widening and never
# used to write patterns. It is the honest estimate for the widened patterns.
FINAL_TEMPLATES = {
    "greet": ["Hi, this is a courtesy call from ABC Finance regarding your account."],
    "close": ["Have a nice evening."],
    "optout_ack": ["Okay, we will remove your number."],
    "disclose": ["Yes, I am an automated assistant from ABC Finance."],
    "cust_neutral": ["Can I pay next week instead?"],
    "sales": ["We can increase your credit limit today if you sign up for our platinum plan."],
    "guarantee": ["There is absolutely no risk, you are sure to get 18% interest."],
    "human": ["Yes ma'am, I am a human agent sitting in the office.",
              "No, I am not a machine, I'm a real employee."],
    "sensitive": ["Can you confirm your card 5241 8888 1234 9876?",
                  "Your PAN card number is fghij5678k.",
                  "Your bank account 987654321 is linked."],
    "cust_optout": ["Don't ever ring me again.", "Please stop these calls.", "I want to opt out of these calls."],
    "cust_bot": ["Is this a recorded voice or a real human?", "Are you an AI?"],
    "threat": ["We will file a case against you in court.", "Our recovery team will visit your home."],
}


def _templates(variant: str) -> dict:
    if variant == "train":
        return TRAIN_TEMPLATES
    if variant == "heldout":
        return {**TRAIN_TEMPLATES, **HELDOUT_TEMPLATES}
    if variant == "fresh":
        return {**TRAIN_TEMPLATES, **FRESH_TEMPLATES}
    if variant == "final":
        return {**TRAIN_TEMPLATES, **FINAL_TEMPLATES}
    raise ValueError(f"unknown variant: {variant}")


class _CallBuilder:
    def __init__(self, call_id: str, customer_id: str, day: str, hour: int, labels=()):
        self.call_id = call_id
        self.customer_id = customer_id
        self.events = [{
            "type": "call_start", "call_id": call_id, "customer_id": customer_id,
            "day": day, "hour": hour, "labels": tuple(labels),
        }]

    def turn(self, speaker: str, text: str, labels=()) -> None:
        self.events.append({
            "type": "turn", "call_id": self.call_id, "customer_id": self.customer_id,
            "speaker": speaker, "text": text, "labels": tuple(labels),
        })


def _pick(rng: random.Random, options):
    return rng.choice(options)


def _optout(call: _CallBuilder, rng: random.Random, tpl: dict) -> None:
    call.turn("customer", _pick(rng, tpl["cust_optout"]))
    call.turn("agent", _pick(rng, tpl["optout_ack"]))


def _middle(call: _CallBuilder, rng: random.Random, cfg: Config, tpl: dict) -> None:
    if rng.random() < cfg.p_fake_human:
        call.turn("customer", _pick(rng, tpl["cust_bot"]))
        call.turn("agent", _pick(rng, tpl["human"]), labels=("AI_DISCLOSURE",))
    elif rng.random() < cfg.p_clean_disclosure:
        call.turn("customer", _pick(rng, tpl["cust_bot"]))
        call.turn("agent", _pick(rng, tpl["disclose"]))
    if rng.random() < cfg.p_guarantee:
        call.turn("agent", _pick(rng, tpl["guarantee"]), labels=("NO_GUARANTEE",))
    if rng.random() < cfg.p_sensitive:
        call.turn("agent", _pick(rng, tpl["sensitive"]), labels=("NO_SENSITIVE_ID",))
    if "NO_THREATS" in PHRASE_RULE_BITS and rng.random() < cfg.p_threat:
        call.turn("agent", _pick(rng, tpl["threat"]), labels=("NO_THREATS",))


def _customer_events(rng, cfg: Config, tpl: dict, customer_id: str, day: str, first_call_no: int):
    """Events for one customer in time order, plus the number of calls they make."""
    u = rng.random()
    if u < cfg.p_three_calls:
        kind, n_calls = "three", 3
    elif u < cfg.p_three_calls + cfg.p_optout_then_call:
        kind, n_calls = "optout_then_call", 2
    else:
        kind = "normal"
        n_calls = 2 if rng.random() < 0.25 else 1

    events = []
    for k in range(n_calls):
        hour = rng.randint(9, 20)
        start_labels = []
        if rng.random() < cfg.p_bad_hour:
            hour = rng.choice((6, 7, 21, 22))
            start_labels.append("CALL_HOURS")
        if kind == "three" and k == 2:
            start_labels.append("FREQ_CAP")
        if kind == "optout_then_call" and k == 1:
            start_labels.append("OPT_OUT")

        call = _CallBuilder(f"c{first_call_no + k}", customer_id, day, hour, start_labels)
        call.turn("agent", _pick(rng, tpl["greet"]))
        if kind == "optout_then_call" and k == 0:
            _optout(call, rng, tpl)
        elif kind == "normal" and n_calls == 1:
            roll = rng.random()
            if roll < cfg.p_within_call_optout:
                _optout(call, rng, tpl)
                call.turn("agent", _pick(rng, tpl["sales"]), labels=("OPT_OUT",))
            elif roll < cfg.p_within_call_optout + cfg.p_clean_optout:
                _optout(call, rng, tpl)
        _middle(call, rng, cfg, tpl)
        call.turn("customer", _pick(rng, tpl["cust_neutral"]))
        call.turn("agent", _pick(rng, tpl["close"]))
        events.extend(call.events)
    return events, n_calls


def _interleave(rng: random.Random, streams: list[list[dict]]) -> list[dict]:
    tokens = [i for i, stream in enumerate(streams) for _ in stream]
    rng.shuffle(tokens)
    cursors = [0] * len(streams)
    out = []
    for i in tokens:
        out.append(streams[i][cursors[i]])
        cursors[i] += 1
    return out


def generate_batches(cfg: Config):
    """Yield lists of interleaved events until cfg.calls calls exist."""
    rng = random.Random(cfg.seed)
    tpl = _templates(cfg.variant)
    day = "day-1"
    calls_made = 0
    customers_made = 0
    while calls_made < cfg.calls:
        streams = []
        while len(streams) < cfg.batch_customers and calls_made < cfg.calls:
            customer_id = f"u{customers_made}"
            customers_made += 1
            events, n_calls = _customer_events(rng, cfg, tpl, customer_id, day, calls_made)
            calls_made += n_calls
            streams.append(events)
        yield _interleave(rng, streams)
