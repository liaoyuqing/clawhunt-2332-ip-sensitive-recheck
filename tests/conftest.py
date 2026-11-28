"""测试公共夹具。所有数据虚构。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.model_client import MockModelClient  # noqa: E402
from tools.fixtures import MODEL_KEYWORDS, WEAK_KEYWORDS  # noqa: E402


@pytest.fixture()
def settings() -> Settings:
    return Settings(batch_size=30, context_size=1, min_model_confidence=0.5)


@pytest.fixture()
def client() -> MockModelClient:
    return MockModelClient(keywords=MODEL_KEYWORDS, weak_keywords=WEAK_KEYWORDS)


@pytest.fixture()
def sample_text() -> str:
    return (
        "本周走访了澄川智造的三位负责人，其中一位提出希望把合作意向书先给到财务。\n\n"
        "对接人陈默留了手机号 13900001234，说工作日下午都在。\n\n"
        "会议室在三层东侧，投影设备需要提前一天预约。\n\n"
        "保密条款约定双方对合作细节均不得对外披露。"
    )
