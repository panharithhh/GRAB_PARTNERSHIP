"""The score and the four rules. Code only, no AI. The team's test imports this file. Owner: FS1"""
import datetime

from app.models.proposal import ScoreFacts

AUDIENCE = {"university_students": 5, "high_school_students": 4, "working_professionals": 3, "community_groups": 3,
            "general_public": 3, "business_owners": 2, "other": 2, "families": 1}
PARKING = {"easy": 0, "limited": 3, "hard": 5}                  # hard parking means more people need a ride
VISIBILITY = {"booth": 2, "stage": 1, "logo": 1, "pickup_point": 1}
CITY_NAMES = {"preah sihanouk": "sihanoukville", "sihanouk ville": "sihanoukville"}
NOT_FOUND = "Not in the proposal"


def _ages(ages: list[str]) -> int:
    """Young people use ride apps most: only 15 to 24 is 5, with one more group 4, with several 2, without them 1."""
    groups = set(ages)
    if not groups:
        return 0
    return {1: 5, 2: 4}.get(len(groups), 2) if "15_24" in groups else 1


def points(f: ScoreFacts) -> dict[str, float]:
    """0 to 5 for each part. A detail that is not in the proposal gives 0."""
    estimates = [f.reach_estimate, f.rides_estimate]
    found = sum(e is not None for e in estimates)
    return {
        "audience_fit": (AUDIENCE.get(f.main_audience, 0) + _ages(f.ages)) / 2,
        "mobility_demand": PARKING.get(f.parking, 0),
        "measurable_value": found * 2 + 1 if found else 0,
        "brand_visibility": sum(VISIBILITY[v] for v in set(f.visibility)),
    }


def weighted(parts: dict[str, float], weights: dict[str, int]) -> dict[str, int]:
    """Points for each part after its weight, for "Score details". Saved in requests.score_parts."""
    return {name: int(parts[name] / 5 * weights[name] + 0.5) for name in parts}


def score(parts: dict[str, float], weights: dict[str, int]) -> int:
    """The parts always add up to the score. The weights come from rules_versions and total 100."""
    return sum(weighted(parts, weights).values())


def score_notes(f: ScoreFacts) -> dict[str, str]:
    """Why each part got its points, for "Score details". Written by code, never by AI."""
    say = lambda x: str(x).replace("_", " ")
    ages = ", ".join(a.replace("_plus", "+").replace("under_", "under ").replace("_", " to ") for a in f.ages)
    return {
        "audience_fit": f"Main audience: {say(f.main_audience) if f.main_audience else NOT_FOUND.lower()}. Ages: {ages or NOT_FOUND.lower()}",
        "mobility_demand": f"Parking: {f.parking}" if f.parking else f"Parking: {NOT_FOUND.lower()}",
        "measurable_value": ". ".join(f"{n}: {format(v, ',') if v is not None else NOT_FOUND.lower()}"
                                      for n, v in (("Reach", f.reach_estimate), ("Rides", f.rides_estimate))),
        "brand_visibility": "Grab gets: " + ", ".join(say(v) for v in f.visibility) if f.visibility else f"What Grab gets: {NOT_FOUND.lower()}",
    }


def rule_checks(*, sent: datetime.date, event_date: datetime.date, city: str, event_type: str, people: int,
                min_weeks: int, min_people: int, reach_percent: int, cities: list[str], event_types: list[str]) -> list[dict]:
    """Saved in requests.rule_checks. A missed rule is only a warning. It never hides a button or declines a request."""
    days = (event_date - sent).days
    reach = people * reach_percent // 100
    place = city.strip().lower()
    return [
        {"rule": "notice", "ok": days >= min_weeks * 7, "text": f"Notice: {days} days (needs {min_weeks * 7})"},
        {"rule": "people", "ok": reach >= min_people, "text": f"People: {people:,} expected, {reach:,} for Grab (needs {min_people:,})"},
        {"rule": "city", "ok": CITY_NAMES.get(place, place) in [c.lower() for c in cities], "text": f"City: {city}"},
        {"rule": "event_type", "ok": event_type.strip().lower() in [t.lower() for t in event_types], "text": f"Event type: {event_type}"},
    ]
