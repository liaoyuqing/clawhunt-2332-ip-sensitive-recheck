"""FastAPI 入口：把「复判 + 合并 + 落库」暴露成两个只读/内部接口。

- POST /api/ip-sensitive/recheck：提交正文，返回标记列表（L1 草稿），同时写入 ip_sensitive_flags
- GET  /api/ip-sensitive/flags：按 document_id 读回已写入的记录（复核队列的数据来源）
- GET  /healthz：存活探针

接口只对内部服务开放，不对外发送，也不返回任何处置结论。
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .db import IpSensitiveFlag, init_schema, make_engine
from .model_client import MockModelClient, build_client
from .pipeline import analyze_document

DEFAULT_ORG = "00000000-0000-0000-0000-000000000001"
DEFAULT_SITE = "00000000-0000-0000-0000-000000000002"


class RecheckRequest(BaseModel):
    document_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1)
    org_id: str = DEFAULT_ORG
    site_id: str = DEFAULT_SITE
    created_by: str = "ip-sensitive-job"


class FlagOut(BaseModel):
    seq: int
    quote: str
    flag_type: str
    detector: str
    confidence: float
    reason: str
    disposition: str
    char_start: int
    char_end: int


class RecheckResponse(BaseModel):
    document_id: str
    segments: int
    records_written: int
    candidates: dict[str, int]
    flags: list[FlagOut]


@dataclass
class Service:
    settings: Settings
    session_factory: sessionmaker

    def session(self) -> Session:
        return self.session_factory()


def create_app(settings: Settings | None = None, client=None) -> FastAPI:
    cfg = settings or Settings.from_env()
    engine = make_engine(cfg.database_url)
    init_schema(engine)
    service = Service(settings=cfg, session_factory=sessionmaker(bind=engine, expire_on_commit=False))
    model_client = client or build_client(cfg, keywords=_default_keywords())

    app = FastAPI(title="ip-sensitive-recheck", version="1.0.0")
    app.state.service = service
    app.state.model_client = model_client

    def get_service() -> Service:
        return service

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"status": "ok", "prompt_version": "ip.sensitive.v1", "config": cfg.public_dict()}

    @app.post("/api/ip-sensitive/recheck", response_model=RecheckResponse)
    def recheck(payload: RecheckRequest, deps: Service = Depends(get_service)) -> RecheckResponse:
        session = deps.session()
        try:
            result = analyze_document(
                payload.text,
                settings=deps.settings,
                client=app.state.model_client,
                session=session,
                org_id=payload.org_id,
                site_id=payload.site_id,
                document_id=payload.document_id,
            )
        finally:
            session.close()
        flags = [
            FlagOut(
                seq=flag.seq,
                quote=flag.quote,
                flag_type=flag.flag_type,
                detector=flag.detector,
                confidence=flag.confidence,
                reason=flag.reason,
                disposition="pending",
                char_start=flag.start,
                char_end=flag.end,
            )
            for flag in result.flags
        ]
        return RecheckResponse(
            document_id=payload.document_id,
            segments=len(result.segments),
            records_written=len(result.rows),
            candidates=result.merge.stats(),
            flags=flags,
        )

    @app.get("/api/ip-sensitive/flags", response_model=list[FlagOut])
    def list_flags(
        document_id: str = Query(min_length=1),
        disposition: str | None = Query(default=None),
        deps: Service = Depends(get_service),
    ) -> list[FlagOut]:
        session = deps.session()
        try:
            query = session.query(IpSensitiveFlag).filter(
                IpSensitiveFlag.document_id == document_id,
                IpSensitiveFlag.deleted_at.is_(None),
            )
            if disposition:
                query = query.filter(IpSensitiveFlag.disposition == disposition)
            rows = query.order_by(IpSensitiveFlag.seq, IpSensitiveFlag.char_start).all()
        finally:
            session.close()
        return [
            FlagOut(
                seq=row.seq,
                quote=row.quote,
                flag_type=row.flag_type,
                detector=row.detector,
                confidence=row.confidence,
                reason=row.reason,
                disposition=row.disposition,
                char_start=row.char_start,
                char_end=row.char_end,
            )
            for row in rows
        ]

    return app


def _default_keywords() -> dict[str, str]:
    """mock provider 使用的标记词表；接真实模型时由 provider=http 覆盖。"""
    from tools.fixtures import MODEL_KEYWORDS, WEAK_KEYWORDS

    merged = dict(WEAK_KEYWORDS)
    merged.update(MODEL_KEYWORDS)
    return merged


app = create_app()
