from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class ClickEvent:
    event_id: UUID
    version_id: int
    occurred_at: datetime
