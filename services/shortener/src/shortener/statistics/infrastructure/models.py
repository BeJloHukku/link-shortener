from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    DateTime,
    ForeignKey,
)
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from shortener.infrastructure.database import Base


class ClickEventRow(Base):
    __tablename__ = "click_events"

    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("link_versions.version_id"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
