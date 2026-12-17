from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

Source = Literal["instagram", "website"]
ServiceType = Literal["website", "mobile", "ai_ml", "custom", "out_of_scope"]
AuthorityType = Literal["owner", "influencer", "none", "unknown"]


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
    need: Optional[str] = None
    service: Optional[ServiceType] = None
    budget_inr: Optional[int] = Field(default=None, ge=0)
    timeline_days: Optional[int] = Field(default=None, ge=0)
    authority: AuthorityType = "unknown"
    low_intent: bool = False


class LLMQualificationOutput(BaseModel):
    """Strict Pydantic schema for LLM JSON output, rejecting score/status injection."""
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = None
    company: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    need: Optional[str] = None
    service: Optional[ServiceType] = None
    budget_inr: Optional[int] = Field(default=None, ge=0)
    timeline_days: Optional[int] = Field(default=None, ge=0)
    authority: AuthorityType = "unknown"
    low_intent: bool = False
    evidence: dict[str, str] = Field(default_factory=dict)

    @field_validator("evidence", mode="before")
    @classmethod
    def _clean_evidence(cls, value):
        if value is None:
            return {}
        if isinstance(value, dict):
            return {str(k): str(v) for k, v in value.items() if v is not None}
        return value

    def to_extraction(self) -> Extraction:
        data = self.model_dump(exclude={"evidence"})
        return Extraction(**data)
