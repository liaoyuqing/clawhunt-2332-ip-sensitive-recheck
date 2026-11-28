"""落库测试：ip_sensitive_flags 的字段、初始处置状态与幂等写入。"""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.db import IpSensitiveFlag, init_schema, make_engine
from app.model_client import MockModelClient
from app.pipeline import analyze_document
from tools.fixtures import MODEL_KEYWORDS, WEAK_KEYWORDS


@pytest.fixture()
def session():
    engine = make_engine("sqlite+pysqlite:///:memory:")
    init_schema(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = factory()
    try:
        yield db
    finally:
        db.close()


def test_columns_include_required_business_fields() -> None:
    columns = set(IpSensitiveFlag.__table__.columns.keys())
    required = {
        "id",
        "org_id",
        "site_id",
        "created_at",
        "created_by",
        "updated_at",
        "deleted_at",
        "document_id",
        "seq",
        "quote",
        "flag_type",
        "detector",
        "confidence",
        "disposition",
    }
    assert required <= columns


def test_written_rows_default_to_pending(settings, sample_text, session) -> None:
    result = analyze_document(
        sample_text,
        settings=settings,
        client=MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS),
        session=session,
        document_id="doc-db-1",
    )
    rows = session.query(IpSensitiveFlag).all()
    assert rows
    assert all(row.disposition == "pending" for row in rows)
    assert all(row.prompt_version == "ip.sensitive.v1" for row in rows)
    assert len(rows) == len(result.flags)


def test_rewrite_same_document_is_idempotent(settings, sample_text, session) -> None:
    client = MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS)
    first = analyze_document(
        sample_text, settings=settings, client=client, session=session, document_id="doc-db-2"
    )
    second = analyze_document(
        sample_text, settings=settings, client=client, session=session, document_id="doc-db-2"
    )
    assert len(first.rows) == len(first.flags)
    assert second.rows == []
    total = session.query(IpSensitiveFlag).count()
    assert total == len(first.flags)


def test_detector_and_flag_type_check_constraints(session) -> None:
    row = IpSensitiveFlag(
        org_id="org-1",
        site_id="site-1",
        document_id="doc-bad",
        seq=1,
        quote="x",
        char_start=0,
        char_end=1,
        flag_type="not_a_type",
        detector="rule",
        confidence=0.9,
        reason="",
    )
    session.add(row)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_soft_delete_filter_keeps_rows(session, settings, sample_text) -> None:
    from datetime import datetime, timezone

    result = analyze_document(
        sample_text,
        settings=settings,
        client=MockModelClient(keywords=MODEL_KEYWORDS),
        session=session,
        document_id="doc-db-3",
    )
    row = result.rows[0]
    row.deleted_at = datetime.now(timezone.utc)
    session.flush()
    visible = session.query(IpSensitiveFlag).filter(IpSensitiveFlag.deleted_at.is_(None)).count()
    assert visible == len(result.rows) - 1


def test_written_records_have_unique_span(settings, sample_text, session) -> None:
    result = analyze_document(
        sample_text,
        settings=settings,
        client=MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS),
        session=session,
        document_id="doc-db-4",
    )
    spans = [(row.seq, row.char_start, row.char_end, row.flag_type) for row in result.rows]
    assert len(spans) == len(set(spans))
