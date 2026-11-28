"""本地起服务：uvicorn app.api:app --port <端口>"""

from __future__ import annotations

from .api import create_app

app = create_app()
