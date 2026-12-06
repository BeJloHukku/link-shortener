from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from shortener.infrastructure.database import Base


class LinkRow(Base):
    __tablename__ = "links"
    __table_args__ = (UniqueConstraint("code", name="uq_links_code"),)

    link_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.user_id"))
    code: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LinkVersionRow(Base):
    __tablename__ = "link_versions"
    __table_args__ = (
        UniqueConstraint("link_id", "version_no", name="uq_link_versions_link_version_no"),
        CheckConstraint("version_no > 0", name="ck_link_versions_version_no_positive"),
        CheckConstraint("click_count >= 0", name="ck_link_versions_click_count_nonnegative"),
    )

    version_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("links.link_id"))
    version_no: Mapped[int]
    target_url: Mapped[str] = mapped_column(Text)
    click_count: Mapped[int] = mapped_column(BigInteger, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
