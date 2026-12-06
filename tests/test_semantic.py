from src.auditor import _DEFAULT_TAGGER, Auditor
from src.rules import C_OPTOUT, PHRASE_RULE_BITS


def test_semantic_layer_is_off_by_default():
    assert Auditor().tagger is None


def test_exemplar_phrasing_is_tagged():
    assert _DEFAULT_TAGGER.tag("Please don't contact me anymore.", "customer") == C_OPTOUT


def test_known_false_alarm_is_documented():
    # Measured failure on the fresh test set: surface overlap with "we will inform the police".
    # Kept as a regression marker; if this ever returns 0, update SUBMISSION.md section 6.
    assert _DEFAULT_TAGGER.tag("Understood, we will not call you again.", "agent") == PHRASE_RULE_BITS["NO_THREATS"]
