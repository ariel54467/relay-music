"""The same blend settings travel through pair, playlist and edited-edge requests."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BAR_COUNTS = (2, 4, 8, 16)
SYNC = ("beat", "phrase", "bass", "eq", "dj")
Technique = Literal[
    "auto", "beat", "phrase", "bass", "eq", "dj", "ambient", "native", "cut", "auto_dj"
]


class Blend(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    tolerance: float = Field(default=0.03, ge=0, le=0.05)
    fade: float | None = Field(default=None, ge=0.5, le=6)
    adaptive: bool = False
    bars: int | None = Field(default=None, description="Synchronized bars, 2, 4, 8 or 16")
    technique: Technique = "auto"

    @field_validator("bars")
    @classmethod
    def valid_duration(cls, value):
        if value is not None and value not in BAR_COUNTS:
            raise ValueError("Choose 2, 4, 8 or 16 bars.")
        return value

    @model_validator(mode="after")
    def compatible(self):
        if not self.adaptive and (self.bars is not None or self.technique != "auto"):
            raise ValueError("Select Adaptive to choose bars or technique.")
        if self.bars and self.technique not in (*SYNC, "auto"):
            raise ValueError("Bar counts require a synchronized blend.")
        if self.fade and (self.bars or self.technique not in ("auto", "native")):
            raise ValueError("Fade seconds apply only to a native fade.")
        return self

    def defaults(self):
        return self.model_dump(include=set(Blend.model_fields))


class CueSettings(Blend):
    end: float | None = Field(default=None, gt=0)
    entry: float | None = Field(default=None, ge=0, le=30)
    candidate: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def adaptive_candidate(self):
        if self.candidate and not self.adaptive:
            raise ValueError("Select Adaptive to audition a candidate.")
        return self

    @property
    def pinned(self):
        return bool(self.candidate or self.fade or self.bars or self.technique != "auto")

    def legacy_controls(self):
        return self.model_dump(include={"tolerance", "end", "entry", "fade"})
