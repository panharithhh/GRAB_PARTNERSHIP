"""What an admin may send. Extra fields are refused."""
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.models.requests import Strict

Name = Annotated[str, StringConstraints(min_length=1, max_length=60)]


class ScoringIn(Strict):
    audience_fit: int = Field(ge=0, le=100)
    mobility_demand: int = Field(ge=0, le=100)
    measurable_value: int = Field(ge=0, le=100)
    brand_visibility: int = Field(ge=0, le=100)
    min_weeks: int = Field(ge=0, le=52)
    min_people: int = Field(ge=0, le=1_000_000)
    reach_percent: int = Field(ge=1, le=100)
    cities: list[Name] = Field(min_length=1, max_length=50)
    event_types: list[Name] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def weights_add_up(self):
        if self.audience_fit + self.mobility_demand + self.measurable_value + self.brand_visibility != 100:
            raise ValueError("The four weights must add up to 100.")
        return self


class SettingsIn(Strict):
    monthly_budget: int = Field(ge=0, le=1_000_000_000)
    max_proposals_per_day: int = Field(ge=1, le=100)
    max_wrong_files_per_day: int = Field(ge=1, le=100)
    offer_days: int = Field(ge=1, le=365)
    quiet_hours: int = Field(ge=0, le=720)
    contact_days: int = Field(ge=1, le=365)
    group_alerts: bool


class BotAnswerIn(Strict):
    question: str = Field(min_length=1, max_length=200)
    answer: str = Field(min_length=1, max_length=1000)
    other_words: str = Field(default="", max_length=500)
    show_as_button: bool = False
    position: int = Field(default=100, ge=0, le=1000)


class StaffPatchIn(Strict):
    role: Literal["reviewer", "admin"] | None = None
    disabled: bool | None = None

    @model_validator(mode="after")
    def something_to_change(self):
        if self.role is None and self.disabled is None:
            raise ValueError("Send role or disabled.")
        return self
