from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

__all__ = ["Sentiment", "SummaryOutput", "SummaryOutputValidationError"]


class Sentiment(str, Enum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"


class SummaryOutput(BaseModel):
    """Contract for what the LLM must return.

    This is the single source of truth for the structured-output shape from
    the assignment brief. Anything the LLM returns is parsed and validated
    against this model before it ever touches the database -- raw model
    text is never trusted or stored directly.
    """

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=4000)
    issue: str = Field(min_length=1, max_length=1000)
    resolution: str = Field(min_length=1, max_length=1000)
    sentiment: Sentiment
    followUpRequired: bool
    followUpAction: Optional[str] = Field(default=None, max_length=1000)

    def model_post_init(self, __context) -> None:
        if self.followUpRequired and not self.followUpAction:
            raise ValueError("followUpAction is required when followUpRequired is true")


class SummaryOutputValidationError(Exception):
    """Raised when the LLM's raw output cannot be parsed/validated into a SummaryOutput."""

    def __init__(self, message: str, *, raw_output: str, cause: Optional[Exception] = None):
        super().__init__(message)
        self.raw_output = raw_output
        self.cause = cause


def parse_summary_output(raw_output: str) -> SummaryOutput:
    """Parse+validate raw LLM text into a SummaryOutput, or raise SummaryOutputValidationError."""
    try:
        return SummaryOutput.model_validate_json(raw_output)
    except ValidationError as exc:
        raise SummaryOutputValidationError(
            "LLM output failed schema validation", raw_output=raw_output, cause=exc
        ) from exc
    except ValueError as exc:
        raise SummaryOutputValidationError(
            "LLM output was not valid JSON", raw_output=raw_output, cause=exc
        ) from exc
