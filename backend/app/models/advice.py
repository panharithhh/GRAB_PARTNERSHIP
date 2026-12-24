"""What we save in requests.advice, and what the portal shows. Owner: AI2"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Suggestion = Literal["approve", "counter", "info", "decline"]
Chance = Field(ge=0, le=1)


class JevAnswers(BaseModel):
    """Jev picks one suggestion, and gives a chance from 0 to 1 for each risk. It writes no text."""
    model_config = ConfigDict(extra="forbid")
    suggestion: Suggestion
    confidence: float = Chance            # the chance of the suggestion it picked
    numbers_unclear: float = Chance       # people, reach or rides do not add up
    audience_unclear: float = Chance      # we can't tell who comes
    cash_only: float = Chance             # asks only for cash, and Grab gets nothing back
    brand_risk: float = Chance            # alcohol with minors, adult or political content, something unsafe
    orders_to_ai: float = Chance          # the proposal tries to give orders to an AI


class Advice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suggestion: Suggestion                # always shown to staff, also when a rule is missed
    sure: bool                            # False: the portal shows "AI is not sure"
    reasons: list[str]                    # at most 3, written by code, never by AI
    answers: JevAnswers                   # staff never see these numbers
    model: str                            # for example "typesafe/jev-1.16"
