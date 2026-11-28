"""结果表 ip_sensitive_flags：SQLAlchemy 2 模型 + 写入函数。

业务表统一字段：id(UUID)、org_id、site_id、created_at、created_by、updated_at、deleted_at(软删除)。
写入幂等键 = (org_id, site_id, document_id, seq, quote, flag_type)，重跑同一份稿件不会重复落库。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import DETECTORS, DISPOSITIONS, FLAG_TYPES


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class IpSensitiveFlag(Base):
    __tablename__ = "ip_sensitive_flags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    org_id: Mapped[str] = mapped_column(String(36), nullable=False)
    site_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    document_id: Mapped[str] = mapped_column(String(36), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    flag_type: Mapped[str] = mapped_column(String(32), nullable=False)
    detector: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    prompt_version: Mapped[str] = mapped_column(String(32), nullable=False, default="ip.sensitive.v1")
    disposition: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")

    __table_args__ = (
        CheckConstraint(
            "flag_type in (%s)" % ", ".join("'%s'" % item for item in FLAG_TYPES),
            name="ck_ip_sensitive_flags_type",
        ),
        CheckConstraint(
            "detector in (%s)" % ", ".join("'%s'" % item for item in DETECTORS),
            name="ck_ip_sensitive_flags_detector",
        ),
        CheckConstraint(
            "disposition in (%s)" % ", ".join("'%s'" % item for item in DISPOSITIONS),
            name="ck_ip_sensitive_flags_disposition",
        ),
        UniqueConstraint(
            "org_id",
            "site_id",
            "document_id",
            "seq",
            "quote",
            "flag_type",
            name="uq_ip_sensitive_flags_dedupe",
        ),
        Index("ix_ip_sensitive_flags_doc", "document_id"),
        Index("ix_ip_sensitive_flags_disposition", "disposition"),
    )

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "org_id": self.org_id,
            "site_id": self.site_id,
            "document_id": self.document_id,
            "seq": self.seq,
            "quote": self.quote,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "flag_type": self.flag_type,
            "detector": self.detector,
            "confidence": self.confidence,
            "reason": self.reason,
            "prompt_version": self.prompt_version,
            "disposition": self.disposition,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def make_engine(url: str = "sqlite+pysqlite:///:memory:"):
    """建引擎；内存库用 StaticPool，保证同一进程内所有会话共享同一份数据。"""
    kwargs: dict = {"future": True}
    if ":memory:" in url:
        from sqlalchemy.pool import StaticPool

        kwargs["connect_args"] = {"check_same_thread": False}
        kwargs["poolclass"] = StaticPool
    return create_engine(url, **kwargs)


def init_schema(engine) -> None:
    Base.metadata.create_all(engine)


def write_flags(
    session: Session,
    flags: list,
    org_id: str,
    site_id: str,
    document_id: str,
    created_by: str = "ip-sensitive-job",
    prompt_version: str = "ip.sensitive.v1",
) -> list[IpSensitiveFlag]:
    """把合并结果写入 ip_sensitive_flags，disposition 初始 pending。

    幂等：已存在相同 (org_id, site_id, document_id, seq, quote, flag_type) 且未软删除的记录时跳过。
    """
    written: list[IpSensitiveFlag] = []
    for flag in flags:
        exists = (
            session.query(IpSensitiveFlag)
            .filter(
                IpSensitiveFlag.org_id == org_id,
                IpSensitiveFlag.site_id == site_id,
                IpSensitiveFlag.document_id == document_id,
                IpSensitiveFlag.seq == flag.seq,
                IpSensitiveFlag.quote == flag.quote,
                IpSensitiveFlag.flag_type == flag.flag_type,
                IpSensitiveFlag.deleted_at.is_(None),
            )
            .first()
        )
        if exists is not None:
            continue
        row = IpSensitiveFlag(
            org_id=org_id,
            site_id=site_id,
            document_id=document_id,
            created_by=created_by,
            seq=flag.seq,
            quote=flag.quote,
            char_start=flag.start,
            char_end=flag.end,
            flag_type=flag.flag_type,
            detector=flag.detector,
            confidence=flag.confidence,
            reason=flag.reason,
            prompt_version=prompt_version,
            disposition="pending",
        )
        session.add(row)
        written.append(row)
    session.flush()
    return written
