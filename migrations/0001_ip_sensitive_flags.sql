-- ip_sensitive_flags 建表脚本（PostgreSQL 16）
-- 与 app/db.py 的 SQLAlchemy 模型一一对应；uuid 由应用生成，故 id 为 varchar(36)。

CREATE TABLE IF NOT EXISTS ip_sensitive_flags (
    id              VARCHAR(36)  NOT NULL PRIMARY KEY,
    org_id          VARCHAR(36)  NOT NULL,
    site_id         VARCHAR(36)  NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    created_by      VARCHAR(64)  NOT NULL DEFAULT 'system',
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,

    document_id     VARCHAR(36)  NOT NULL,
    seq             INTEGER      NOT NULL,
    quote           TEXT         NOT NULL,
    char_start      INTEGER      NOT NULL,
    char_end        INTEGER      NOT NULL,
    flag_type       VARCHAR(32)  NOT NULL,
    detector        VARCHAR(16)  NOT NULL,
    confidence      DOUBLE PRECISION NOT NULL,
    reason          VARCHAR(80)  NOT NULL DEFAULT '',
    prompt_version  VARCHAR(32)  NOT NULL DEFAULT 'ip.sensitive.v1',
    disposition     VARCHAR(16)  NOT NULL DEFAULT 'pending',

    CONSTRAINT ck_ip_sensitive_flags_type
        CHECK (flag_type IN ('third_party_personal', 'unpublished_business', 'unlicensed_brand', 'other')),
    CONSTRAINT ck_ip_sensitive_flags_detector
        CHECK (detector IN ('rule', 'model', 'rule+model')),
    CONSTRAINT ck_ip_sensitive_flags_disposition
        CHECK (disposition IN ('pending', 'confirmed', 'ignored', 'edited')),
    CONSTRAINT uq_ip_sensitive_flags_dedupe
        UNIQUE (org_id, site_id, document_id, seq, quote, flag_type)
);

CREATE INDEX IF NOT EXISTS ix_ip_sensitive_flags_doc ON ip_sensitive_flags (document_id);
CREATE INDEX IF NOT EXISTS ix_ip_sensitive_flags_disposition ON ip_sensitive_flags (disposition);
CREATE INDEX IF NOT EXISTS ix_ip_sensitive_flags_org_doc ON ip_sensitive_flags (org_id, document_id);
