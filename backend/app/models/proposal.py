"""The fixed shape of the AI read. None or an empty list means "not in the PDF". Never fill it with a guess. Owner: AI1"""
import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EventType = Literal["Festival", "Concert", "Sports", "University", "Conference", "Exhibition", "Market", "Community",
                    "Private", "Religious", "Political", "Other"]
Audience = Literal["high_school_students", "university_students", "working_professionals", "business_owners",
                   "families", "community_groups", "general_public", "other"]
AgeGroup = Literal["under_15", "15_24", "25_44", "45_plus"]
Parking = Literal["easy", "limited", "hard"]
Visibility = Literal["booth", "stage", "logo", "pickup_point"]


class Package(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    name: str
    amount: float | None = Field(default=None, ge=0)  # None: the bot asks for it before Confirm
    includes: str = ""


class ScoreFacts(BaseModel):
    """Only for the score. The bot never asks for these. Not in the PDF = 0 points."""
    model_config = ConfigDict(extra="forbid")
    main_audience: Audience | None = None          # the biggest group, not every group that is mentioned
    ages: list[AgeGroup] = []
    parking: Parking | None = None                 # hard = very hard, or no parking
    reach_estimate: int | None = Field(default=None, ge=0)   # people who will see the event, as written in the PDF
    rides_estimate: int | None = Field(default=None, ge=0)
    visibility: list[Visibility] = []              # what Grab gets


class ProposalRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_proposal: bool
    is_single_event: bool = True                   # False: a long deal or many events
    name: str | None = None
    type: EventType | None = None
    city: str | None = None                        # one of the 25 provinces and cities. A town goes in venue
    date: datetime.date | None = None
    venue: str | None = None
    people: int | None = Field(default=None, gt=0)
    support_amount: float | None = Field(default=None, ge=0)
    support_note: str = ""
    packages: list[Package] = []
    # another ride app that sponsors the event. Staff see the name. It is not a rule and does not change the score
    rival_app: str | None = None
    score_facts: ScoreFacts = ScoreFacts()
