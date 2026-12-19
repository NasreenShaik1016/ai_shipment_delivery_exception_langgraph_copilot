from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ResolutionOutput(BaseModel):
    is_exception: Literal["YES", "NO"] = Field(
        description="Whether this delivery event is a real actionable exception")
    resolution: Literal["RESCHEDULE", "REROUTE_TO_LOCKER", "REPLACE", "RETURN_TO_SENDER", "HOLD_FOR_ADDRESS_VERIFICATION","N/A"] = Field(
        description="Resolution action. N/A if is_exception is NO")
    rationale: str = Field(description="Step-by-step reasoning for the decision")

    @model_validator(mode="after")
    def validate_consistency(self):
        if self.is_exception == "YES" and self.resolution == "N/A":
            raise ValueError("resolution cannot be N/A when is_exception is YES")
        if self.is_exception == "NO" and self.resolution != "N/A":
            raise ValueError("resolution must be N/A when is_exception is NO")
        return self


class CommunicationOutput(BaseModel):
    tone_label: Literal["FORMAL", "CASUAL"] = Field(description="Tone of the message")
    communication_message: str = Field(description="The customer-facing notification message")


class CriticResolutionOutput(BaseModel):
    decision: Literal["ACCEPT", "ESCALATE", "REVISE"]
    rationale: str


class CriticCommunicationOutput(BaseModel):
    decision: Literal["ACCEPT", "ESCALATE"]
    rationale: str