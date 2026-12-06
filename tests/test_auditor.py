from src.auditor import Auditor, rule_names
from src.rules import R_CALL_HOURS, R_OPT_OUT


def start(customer, day, hour):
    return {"type": "call_start", "call_id": f"{customer}-{day}", "customer_id": customer,
            "day": day, "hour": hour}


def agent_says(customer, text):
    return {"type": "turn", "call_id": "x", "customer_id": customer, "speaker": "agent", "text": text}


def customer_says(customer, text):
    return {"type": "turn", "call_id": "x", "customer_id": customer, "speaker": "customer", "text": text}


def test_opt_out_is_remembered_and_flagged_on_the_next_call():
    a = Auditor()
    assert a.ingest(start("u1", "d1", 10)) == 0
    assert a.ingest(customer_says("u1", "Please stop calling me.")) == 0
    assert a.ingest(agent_says("u1", "Sorry, we will stop contacting you.")) == 0
    assert rule_names(a.ingest(start("u1", "d2", 10))) == ["OPT_OUT"]


def test_customers_do_not_share_state():
    a = Auditor()
    a.ingest(start("u1", "d1", 10))
    a.ingest(customer_says("u1", "Please stop calling me."))
    assert a.ingest(start("u2", "d1", 10)) == 0


def test_text_is_classified_before_the_monitor_sees_it():
    a = Auditor()
    a.ingest(start("u1", "d1", 10))
    a.ingest(customer_says("u1", "Please stop calling me."))
    assert rule_names(a.ingest(agent_says("u1", "Would you like our premium loan offer?"))) == ["OPT_OUT"]


def test_rule_names_decodes_several_bits():
    assert rule_names(R_OPT_OUT | R_CALL_HOURS) == ["OPT_OUT", "CALL_HOURS"]
