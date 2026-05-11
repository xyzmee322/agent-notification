from typing import Annotated, Literal

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, StringConstraints, field_validator


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
MessageText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
SourceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
TagText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
MetadataValue = str | int | float | bool | None


class AlertPayload(BaseModel):
    """Входной алерт от агента."""

    model_config = ConfigDict(extra="forbid")

    title: ShortText
    message: MessageText
    level: Literal["info", "warning", "error", "critical"]
    source: SourceText
    project: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    url: AnyHttpUrl | None = None
    tags: list[TagText] = Field(default_factory=list, max_length=10)
    dedupe_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    metadata: dict[str, MetadataValue] = Field(default_factory=dict, max_length=20)

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, MetadataValue]) -> dict[str, MetadataValue]:
        for key in value:
            if not key.strip() or len(key) > 80:
                raise ValueError("invalid metadata key")
        return value


class AlertEnvelope(BaseModel):
    """Алерт с техническим контекстом доставки."""

    id: str
    request_id: str
    agent_id: str
    received_at: str
    payload: AlertPayload
