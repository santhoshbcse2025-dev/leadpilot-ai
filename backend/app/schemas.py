from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

Source = Literal["instagram", "website"]


class Inbound(BaseModel):
    """One normalised enquiry, whatever channel it came from."""
    source: Source
    event_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    handle: Optional[str] = None


class Extraction(BaseModel):
    """Facts only. No score field exists, so a model or message cannot set one."""
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = None
    company: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    service: Optional[Literal["website", "mobile", "ai_ml", "custom", "out_of_scope"]] = None
    budget_inr: Optional[int] = Field(default=None, ge=0)
    timeline_days: Optional[int] = Field(default=None, ge=0)
    authority: Literal["owner", "influencer", "none", "unknown"] = "unknown"
    low_intent: bool = False
