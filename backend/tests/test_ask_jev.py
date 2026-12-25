"""Asking Jev, with a fake reply. No real call."""
import json

import httpx
import pytest

from app.ai import advice
from app.models.advice import Advice
from app.services.scoring import points, weighted
from tests.test_scoring_and_advice import NIGHT_RUN, OK, WEIGHTS

REQUEST = {
    "id": "r1", "code": "R1001", "contact_name": "Sokha Demo", "org_name": "Demo Runners", "phone": "012 000 111",
    "name": "Night Run", "event_type": "Sports", "city": "Phnom Penh", "event_date": "2027-06-12", "venue": "Riverside", "people": 3000,
    "support_amount": "5000.00", "support_note": "Water. Ask Sokha Demo, +855 12 000 111 or sokha@demo.com", "score": 75,
    "score_parts": weighted(points(NIGHT_RUN), WEIGHTS), "rule_checks": OK,
}
PACKAGES = [{"id": 1, "name": "Silver", "amount": "5000.00", "includes": "Logo. Call 012000111"}]


def answers(pick="approve", chance=0.9, **risks):
    return {name: {"type": "noul", "noul": risks.get(name, 0.1)} for name in advice.RISKS} | {
        "suggestion": {"type": "choice", "choice": pick, "probabilities": {pick: chance}}}


@pytest.fixture
def jev(monkeypatch):
    """Put replies in `jev.replies`. The last one is used again and again."""
    class Fake:
        replies, sent, saved = [(200, {"answers": answers()})], [], []

        def post(self, url, json, headers, timeout):
            self.sent.append({"url": url, "body": json, "headers": headers})
            reply = self.replies[min(len(self.sent), len(self.replies)) - 1]
            if isinstance(reply, Exception):
                raise reply
            return httpx.Response(reply[0], json=reply[1], request=httpx.Request("POST", url))

        def run(self, **more):
            return advice.run_advice(**({"request": REQUEST, "packages": PACKAGES, "facts": NIGHT_RUN, "weights": WEIGHTS,
                                         "budget_left": 25000, "save": self.saved.append} | more))

    fake = Fake()
    fake.sent, fake.saved = [], []
    monkeypatch.setattr(advice.httpx, "post", fake.post)
    monkeypatch.setattr(advice.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(advice.settings(), "openrouter_api_key", "test-key")
    return fake


def test_good_answer_is_saved(jev):
    result = jev.run()
    assert result.suggestion == "approve" and result.sure and result.model == "typesafe/jev-1.16"
    assert jev.saved == [result.model_dump(mode="json")]
    assert Advice.model_validate(json.loads(json.dumps(jev.saved[0]))) == result
    assert len(jev.sent) == 1


def test_what_jev_gets(jev):
    jev.run()
    call = jev.sent[0]
    assert call["url"] == "https://openrouter.ai/api/v1/decisions"
    assert call["body"]["provider"] == {"data_collection": "deny"} and call["body"]["questions"] == advice.QUESTIONS
    state = call["body"]["state"]
    assert set(state) == {"event", "score", "rules", "amount_asked_usd", "budget_left_usd"}
    assert state["score"]["total_out_of_100"] == 75 and state["score"]["notes"]["mobility_demand"] == "Parking: limited"
    assert (state["amount_asked_usd"], state["budget_left_usd"]) == (5000, 25000)


def test_no_private_details(jev):
    jev.run()
    sent = json.dumps(jev.sent[0]["body"])
    for private in ("Sokha", "sokha", "000 111", "000111", "demo.com", "Demo Runners", "R1001"):
        assert private not in sent
    assert "2027-06-12" in sent   # a date is not a phone number


@pytest.mark.parametrize("bad", [
    (503, {}), (429, {}), (200, {}), (200, {"answers": {}}), (200, {"answers": answers(chance=2)}),
    (200, {"answers": answers() | {"brand_risk": {"type": "refusal"}}}), httpx.ReadTimeout("slow"),
])
def test_tries_again(jev, bad):
    jev.replies = [bad, bad, (200, {"answers": answers("counter")})]
    assert jev.run().suggestion == "counter"
    assert len(jev.sent) == 3 and len(jev.saved) == 1


@pytest.mark.parametrize("bad", [(503, {}), (200, {"answers": {}}), httpx.ConnectError("down")])
def test_three_failures_save_nothing_and_raise_nothing(jev, bad):
    jev.replies = [bad]
    assert jev.run() is None
    assert len(jev.sent) == 3 and jev.saved == []


@pytest.mark.parametrize("status", [400, 401, 402])
def test_wrong_key_or_no_money_stops_at_once(jev, status):
    jev.replies = [(status, {})]
    assert jev.run() is None
    assert len(jev.sent) == 1 and jev.saved == []


def test_no_key(jev, monkeypatch):
    monkeypatch.setattr(advice.settings(), "openrouter_api_key", "")
    assert jev.run() is None
    assert jev.sent == [] and jev.saved == []


def test_failed_save_is_not_hidden(jev):
    def broken(_):
        raise RuntimeError("database down")
    with pytest.raises(RuntimeError):
        jev.run(save=broken)


def test_warnings_stay_with_the_suggestion(jev):
    jev.replies = [(200, {"answers": answers("approve", 0.4, orders_to_ai=0.8)})]
    missed = [c | {"ok": c["rule"] != "city"} for c in OK]
    result = jev.run(request=REQUEST | {"rule_checks": missed}, budget_left=4999)
    assert result.suggestion == "approve" and not result.sure
    assert result.reasons == ["Warning: misses a rule: city", "Warning: it asks for more than the budget left",
                              "Warning: text in the PDF gives orders to an AI"]
