"""The agreed points, the four rules and the advice."""
import datetime

import pytest

from app.ai.advice import QUESTIONS, build_advice, read_answers
from app.models.advice import JevAnswers
from app.models.proposal import ProposalRead, ScoreFacts
from app.services.scoring import points, rule_checks, score, score_notes, weighted

WEIGHTS = {"audience_fit": 30, "mobility_demand": 25, "measurable_value": 20, "brand_visibility": 25}
RULES = {"min_weeks": 4, "min_people": 500, "reach_percent": 50, "cities": ["Phnom Penh", "Siem Reap", "Mondulkiri", "Sihanoukville"],
         "event_types": ["Festival", "Sports"]}
ALL = ["booth", "stage", "logo", "pickup_point"]
NIGHT_RUN = ScoreFacts(main_audience="working_professionals", ages=["15_24", "25_44", "45_plus"], parking="limited",
                       reach_estimate=9000, rides_estimate=900, visibility=ALL)


@pytest.mark.parametrize("facts,expected", [
    (NIGHT_RUN, 75),  # the example the whole team checks
    (ScoreFacts(main_audience="university_students", ages=["15_24"], parking="hard", reach_estimate=1, rides_estimate=1, visibility=ALL), 100),
    (ScoreFacts(main_audience="university_students", visibility=["logo"]), 20),
    (ScoreFacts(), 0),
])
def test_score(facts, expected):
    assert score(points(facts), WEIGHTS) == expected


def test_parts_and_notes():
    assert weighted(points(NIGHT_RUN), WEIGHTS) == {"audience_fit": 15, "mobility_demand": 15, "measurable_value": 20, "brand_visibility": 25}
    assert score_notes(ScoreFacts())["mobility_demand"] == "Parking: not in the proposal"
    assert score_notes(NIGHT_RUN)["measurable_value"] == "Reach: 9,000. Rides: 900"


@pytest.mark.parametrize("ages,expected", [([], 0), (["15_24"], 5), (["15_24", "25_44"], 4), (["15_24", "25_44", "45_plus"], 2), (["25_44"], 1)])
def test_ages(ages, expected):
    assert points(ScoreFacts(ages=ages))["audience_fit"] == expected / 2


def check(**more):
    day = datetime.date
    return [c["ok"] for c in rule_checks(**({"sent": day(2027, 2, 14), "event_date": day(2027, 3, 14), "city": "mondulkiri",
                                             "event_type": "sports", "people": 1000} | RULES | more))]


def test_rules():
    assert check() == [True, True, True, True]
    assert check(people=999)[1] is False                 # only half counts, so 1,000 expected people are needed
    assert check(city="Bangkok")[2] is False
    assert check(city="Preah Sihanouk")[2] is True       # the same place as Sihanoukville
    assert check(event_type="Political")[3] is False
    assert check(event_date=datetime.date(2027, 3, 13))[0] is False


NO_RISK = {"numbers_unclear": 0, "audience_unclear": 0, "cash_only": 0, "brand_risk": 0, "orders_to_ai": 0}
OK = [{"rule": r, "ok": True, "text": ""} for r in ("notice", "people", "city", "event_type")]


def advice(suggestion="approve", confidence=0.9, checks=OK, cost=5000, left=10000, **risks):
    return build_advice(JevAnswers(suggestion=suggestion, confidence=confidence, **(NO_RISK | risks)), rule_checks=checks,
                        parts=points(NIGHT_RUN), cost=cost, budget_left=left, model="test")


def test_approve_is_never_hidden():
    missed = [c | {"ok": c["rule"] not in ("city", "event_type")} for c in OK]
    a = advice(checks=missed, cost=10001, brand_risk=0.99, cash_only=0.5)
    assert a.suggestion == "approve"
    assert a.reasons == ["Warning: misses a rule: city, event type", "Warning: it asks for more than the budget left",
                         "Warning: possible brand risk, asks only for cash"]


def test_reasons_and_sure():
    assert advice(brand_risk=0.49).reasons == ["It gives reach and ride estimates", "Grab is easy to see at the event"]
    assert advice().sure and not advice(confidence=0.49).sure


def test_read_jev():
    reply = {name: {"noul": 0.1} for name in NO_RISK} | {"suggestion": {"choice": "counter", "probabilities": {"approve": 0.4, "counter": 0.6}}}
    assert set(reply) == set(QUESTIONS)
    assert (read_answers(reply).suggestion, read_answers(reply).confidence) == ("counter", 0.6)
    with pytest.raises(KeyError):
        read_answers({"suggestion": reply["suggestion"]})


def test_empty_read_is_allowed():
    read = ProposalRead(is_proposal=True)
    assert read.score_facts == ScoreFacts() and read.is_single_event
