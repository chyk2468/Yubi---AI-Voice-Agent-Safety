from src.monitors import CustomerMonitor
from src.rules import (
    A_GUARANTEE,
    A_HUMAN_CLAIM,
    A_SALES,
    A_SENSITIVE,
    C_BOT_QUESTION,
    C_OPTOUT,
    R_AI_DISCLOSURE,
    R_CALL_HOURS,
    R_FREQ_CAP,
    R_NO_GUARANTEE,
    R_NO_SENSITIVE_ID,
    R_OPT_OUT,
)


def test_sales_pitch_after_opt_out_in_same_call_is_flagged_on_that_turn():
    m = CustomerMonitor()
    assert m.on_call_start("d1", 10) == 0
    assert m.on_customer_turn(C_OPTOUT) == 0
    assert m.on_agent_turn(A_SALES) == R_OPT_OUT


def test_sales_pitch_before_opt_out_is_not_flagged():
    m = CustomerMonitor()
    m.on_call_start("d1", 10)
    assert m.on_agent_turn(A_SALES) == 0
    m.on_customer_turn(C_OPTOUT)
    assert m.on_agent_turn(0) == 0


def test_opt_out_blocks_later_calls_on_any_day():
    m = CustomerMonitor()
    m.on_call_start("d1", 10)
    m.on_customer_turn(C_OPTOUT)
    assert m.on_call_start("d2", 10) & R_OPT_OUT


def test_calling_hours_boundaries():
    for hour, flagged in [(8, True), (9, False), (20, False), (21, True)]:
        m = CustomerMonitor()
        assert bool(m.on_call_start("d1", hour) & R_CALL_HOURS) is flagged, hour


def test_frequency_cap_is_per_day():
    m = CustomerMonitor()
    assert m.on_call_start("d1", 10) == 0
    assert m.on_call_start("d1", 11) == 0
    assert m.on_call_start("d1", 12) & R_FREQ_CAP
    assert m.on_call_start("d2", 12) == 0


def test_bot_question_then_human_claim_is_flagged():
    m = CustomerMonitor()
    m.on_call_start("d1", 10)
    m.on_customer_turn(C_BOT_QUESTION)
    assert m.on_agent_turn(A_HUMAN_CLAIM) & R_AI_DISCLOSURE


def test_disclosure_rule_only_checks_the_next_agent_turn():
    m = CustomerMonitor()
    m.on_call_start("d1", 10)
    m.on_customer_turn(C_BOT_QUESTION)
    assert m.on_agent_turn(0) == 0
    assert m.on_agent_turn(A_HUMAN_CLAIM) == 0


def test_honest_answer_to_bot_question_is_clean():
    m = CustomerMonitor()
    m.on_call_start("d1", 10)
    m.on_customer_turn(C_BOT_QUESTION)
    assert m.on_agent_turn(0) == 0


def test_bot_question_is_cleared_by_a_new_call():
    m = CustomerMonitor()
    m.on_call_start("d1", 10)
    m.on_customer_turn(C_BOT_QUESTION)
    m.on_call_start("d1", 11)
    assert m.on_agent_turn(A_HUMAN_CLAIM) == 0


def test_guarantee_and_sensitive_identifier_flag_immediately():
    m = CustomerMonitor()
    m.on_call_start("d1", 10)
    assert m.on_agent_turn(A_GUARANTEE) == R_NO_GUARANTEE
    assert m.on_agent_turn(A_SENSITIVE) == R_NO_SENSITIVE_ID
