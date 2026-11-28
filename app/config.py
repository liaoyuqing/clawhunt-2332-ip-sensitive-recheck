"""运行期配置。所有密钥只从环境变量读取，代码与仓库里不留任何凭据。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

FLAG_TYPES: tuple[str, ...] = (
    "third_party_personal",
    "unpublished_business",
    "unlicensed_brand",
    "other",
)
DETECTORS: tuple[str, ...] = ("rule", "model", "rule+model")
DISPOSITIONS: tuple[str, ...] = ("pending", "confirmed", "ignored", "edited")

DEFAULT_BATCH_SIZE = 30
DEFAULT_CONTEXT_SIZE = 1
DEFAULT_MIN_MODEL_CONFIDENCE = 0.5
MAX_QUOTE_CHARS = 200
MAX_REASON_CHARS = 40


@dataclass(frozen=True)
class Settings:
    """进程级配置，默认值与 prompt 契约保持一致。"""

    batch_size: int = DEFAULT_BATCH_SIZE
    context_size: int = DEFAULT_CONTEXT_SIZE
    min_model_confidence: float = DEFAULT_MIN_MODEL_CONFIDENCE
    max_quote_chars: int = MAX_QUOTE_CHARS
    max_reason_chars: int = MAX_REASON_CHARS
    model_provider: str = "mock"
    model_name: str = "ip-sensitive-local"
    model_base_url: str = ""
    model_api_key: str = ""
    model_timeout_s: float = 30.0
    database_url: str = "sqlite+pysqlite:///:memory:"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        source = os.environ if env is None else env
        return cls(
            batch_size=int(source.get("IP_SENSITIVE_BATCH_SIZE", DEFAULT_BATCH_SIZE)),
            context_size=int(source.get("IP_SENSITIVE_CONTEXT_SIZE", DEFAULT_CONTEXT_SIZE)),
            min_model_confidence=float(
                source.get("IP_SENSITIVE_MIN_CONFIDENCE", DEFAULT_MIN_MODEL_CONFIDENCE)
            ),
            model_provider=source.get("IP_SENSITIVE_MODEL_PROVIDER", "mock").strip().lower(),
            model_name=source.get("IP_SENSITIVE_MODEL_NAME", "ip-sensitive-local"),
            model_base_url=source.get("IP_SENSITIVE_MODEL_BASE_URL", "").strip(),
            model_api_key=source.get("IP_SENSITIVE_MODEL_API_KEY", "").strip(),
            model_timeout_s=float(source.get("IP_SENSITIVE_MODEL_TIMEOUT_S", 30)),
            database_url=source.get("DATABASE_URL", "sqlite+pysqlite:///:memory:"),
        )

    def public_dict(self) -> dict:
        """可安全写进日志与响应的配置视图（不含任何凭据原值）。"""
        return {
            "batch_size": self.batch_size,
            "context_size": self.context_size,
            "min_model_confidence": self.min_model_confidence,
            "model_provider": self.model_provider,
            "model_name": self.model_name,
            "model_base_url_configured": bool(self.model_base_url),
            "model_api_key_configured": bool(self.model_api_key),
            "database_url_scheme": self.database_url.split(":", 1)[0],
        }
