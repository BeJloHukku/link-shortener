from __future__ import annotations

import os
from datetime import (
    UTC,
    datetime,
)
from re import fullmatch
from typing import Annotated
from uuid import UUID

from aio_pika.abc import (
    AbstractChannel,
    AbstractQueue,
)
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
)

from shortener.events import ClickEvent

CLICK_QUEUE = "shortener.clicks"


class ClickMessage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    event_id: UUID
    version_id: Annotated[int, Field(gt=0, le=2**63 - 1)]
    occurred_at: AwareDatetime

    @field_validator("occurred_at", mode="before")
    @classmethod
    def verify_utc_wire_format(cls, value: object, info: ValidationInfo) -> object:
        if info.mode != "json":
            return value
        if not isinstance(value, str) or not fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
            r"(?:\.[0-9]+)?(?:Z|\+00:00)",
            value,
        ):
            raise ValueError("Click event timestamps must be ISO 8601 in UTC.")
        return datetime.fromisoformat(value)

    @classmethod
    def from_event(cls, event: ClickEvent) -> ClickMessage:
        return cls(
            event_id=event.event_id,
            version_id=event.version_id,
            occurred_at=event.occurred_at.astimezone(UTC),
        )

    def to_event(self) -> ClickEvent:
        return ClickEvent(self.event_id, self.version_id, self.occurred_at)


async def declare_click_queue(channel: AbstractChannel) -> AbstractQueue:
    return await channel.declare_queue(CLICK_QUEUE, durable=True)


def rabbitmq_url() -> str:
    return os.environ.get("RABBITMQ_URL", "amqp://localhost/")
