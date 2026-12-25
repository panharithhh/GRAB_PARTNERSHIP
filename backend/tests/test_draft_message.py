""""Write a draft", with a fake Gemini. No real call."""
import pytest

from app.ai import draft_message
from app.ai.draft_message import NO_TOPIC, TOPICS, is_safe, write_draft
from tests.test_ask_jev import REQUEST

GOOD = "Thank you for telling us about Night Run. Could you tell us more about who will come?"


@pytest.fixture
def gemini(monkeypatch):
    class Fake:
        def __init__(self):
            self.replies, self.prompts = [GOOD], []

        def ask(self, prompt):
            self.prompts.append(prompt)
            reply = self.replies[min(len(self.prompts), len(self.replies)) - 1]
            if isinstance(reply, Exception):
                raise reply
            return reply

    fake = Fake()
    monkeypatch.setattr(draft_message, "_ask_gemini", fake.ask)
    monkeypatch.setattr(draft_message.settings(), "gemini_api_key", "test-key")
    return fake


@pytest.mark.parametrize("kind", ["info", "counter"])
def test_good_draft(gemini, kind):
    assert write_draft(kind, REQUEST) == GOOD
    assert len(gemini.prompts) == 1


@pytest.mark.parametrize("bad", [
    "We can offer $4,000.", "How about 4000?", "We suggest four thousand dollars.", "Your score is low.", "It misses a rule.",
    "It does not meet our criteria.", "This is over our budget.", "The price is too high.", "Good news, it is approved!",
    "We will approve it soon.", "We promise to help.", "We guarantee a booth.", "We will support your event.", "Grab can sponsor you.",
    "We'll gladly support this.", "We are happy to sponsor it.", "Dear [Name], who will come?", "", "a" * 501,
])
def test_bad_draft_is_thrown_away(gemini, bad):
    assert not is_safe(bad, "Night Run")
    gemini.replies = [bad]
    assert write_draft("counter", REQUEST) is None
    assert len(gemini.prompts) == 2


def test_second_try_can_be_good(gemini):
    gemini.replies = ["We can offer $4,000.", GOOD]
    assert write_draft("info", REQUEST) == GOOD


def test_event_name_may_have_a_number():
    assert is_safe("Could you tell us who will come to Night Run 2027?", "Night Run 2027")
    assert not is_safe("Night Run 2027 can get 2,000.", "Night Run 2027")


def test_gemini_fails(gemini):
    gemini.replies = [RuntimeError("down")]
    assert write_draft("info", REQUEST) is None


def test_no_key(gemini, monkeypatch):
    monkeypatch.setattr(draft_message.settings(), "gemini_api_key", "")
    assert write_draft("info", REQUEST) is None
    assert gemini.prompts == []


def test_wrong_kind(gemini):
    with pytest.raises(KeyError):
        write_draft("decline", REQUEST)


def test_gemini_never_gets_private_details_or_money(gemini):
    write_draft("counter", REQUEST | {"venue": "Riverside, call Sokha Demo 012 000 111", "agreed_amount": 4321})
    for private in ("Sokha", "000 111", "5000", "4321", "75", "Demo Runners"):
        assert private not in gemini.prompts[0]


@pytest.mark.parametrize("answers,topic", [
    ({"audience_unclear": 0.5, "numbers_unclear": 0.4}, TOPICS["audience_unclear"]),
    ({"audience_unclear": 0.6, "numbers_unclear": 0.9}, TOPICS["numbers_unclear"]),
    ({"audience_unclear": 0.49}, NO_TOPIC),
    ({"orders_to_ai": 1.0}, NO_TOPIC),
])
def test_topic_comes_from_the_warnings(gemini, answers, topic):
    write_draft("info", REQUEST | {"advice": {"answers": answers}})
    assert topic in gemini.prompts[0]


def test_no_advice_yet(gemini):
    write_draft("info", REQUEST | {"advice": None})
    assert NO_TOPIC in gemini.prompts[0]
