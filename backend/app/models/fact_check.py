"""What we save in requests.fact_check, and what the portal shows. Owner: AI2"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    url: str                              # always from the search, never from AI


class Found(BaseModel):
    model_config = ConfigDict(extra="forbid")
    found: bool                           # False only means we did not find a page. It never means the event is fake
    links: list[Link] = Field(max_length=3)


class FactCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: Found
    organization: Found | None            # None: not searched
    checked_at: datetime
