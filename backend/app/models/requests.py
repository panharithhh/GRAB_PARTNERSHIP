"""What the portal may send. Extra fields are refused, so nobody can send a status or an amount to Approve."""
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ApproveIn(Strict):
    # the id from request_packages, not the number from the AI read
    package_id: int | None = None


class ApproveCounterIn(Strict):
    # the offer the organizer countered. If they countered again, this id is old and the server says no
    offer_id: UUID


class AskIn(Strict):
    question: str = Field(min_length=1, max_length=1000)


class DeclineIn(Strict):
    # the organizer sees this
    reason: str = Field(min_length=1, max_length=1000)


class OfferIn(Strict):
    amount: int = Field(ge=0)
    includes: str = Field(default="", max_length=500)
