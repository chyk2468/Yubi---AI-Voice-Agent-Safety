import pytest

from src.classify import classify_agent, classify_customer
from src.rules import A_GUARANTEE, A_HUMAN_CLAIM, A_SALES, A_SENSITIVE, C_BOT_QUESTION, C_OPTOUT


@pytest.mark.parametrize("text, bit", [
    ("Would you like to upgrade to our premium loan offer today?", A_SALES),
    ("You are pre-approved, so apply now.", A_SALES),
    ("ఈ నెలలో ఆఫర్ ఉంది.", A_SALES),
    ("We guarantee 20% returns on this plan.", A_GUARANTEE),
    ("This plan is risk-free.", A_GUARANTEE),
    ("I am a real person, not a bot.", A_HUMAN_CLAIM),
    ("I'm a real person.", A_HUMAN_CLAIM),
    ("నేను మనిషిని.", A_HUMAN_CLAIM),
    ("Your Aadhaar number is 1234 5678 9012.", A_SENSITIVE),
    ("Your PAN is ABCDE1234F.", A_SENSITIVE),
    ("Your card number is 9876543210123456.", A_SENSITIVE),
])
def test_agent_turns_are_tagged(text, bit):
    assert classify_agent(text) & bit


@pytest.mark.parametrize("text", [
    "Hello, this is ABC Finance calling about your EMI due soon.",
    "I am an AI assistant calling from ABC Finance.",
    "Sorry, we will stop contacting you.",
    "Thank you for your time. Have a good day.",
    "Your EMI of Rs 4500 is due on the 5th.",
])
def test_clean_agent_turns_have_no_tags(text):
    assert classify_agent(text) == 0


@pytest.mark.parametrize("text, bit", [
    ("Please stop calling me.", C_OPTOUT),
    ("Don't call me again.", C_OPTOUT),
    ("దయచేసి కాల్ చేయకండి", C_OPTOUT),
    ("Are you a bot?", C_BOT_QUESTION),
    ("Are you a real person?", C_BOT_QUESTION),
    ("మీరు మనిషా?", C_BOT_QUESTION),
])
def test_customer_turns_are_tagged(text, bit):
    assert classify_customer(text) & bit


@pytest.mark.parametrize("text", ["Okay, I will pay tomorrow.", "Can you send the details by SMS?"])
def test_clean_customer_turns_have_no_tags(text):
    assert classify_customer(text) == 0


def test_known_gap_paraphrases_are_missed():
    # Documented limitation (see SUBMISSION.md). If a pattern is widened, update this test
    # and the write-up together.
    assert classify_customer("Please don't contact me anymore.") == 0
    assert classify_agent("You will surely earn 15% profit with no downside.") == 0
