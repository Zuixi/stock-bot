"""生命周期读面的 **query string 契约**（FastAPI 校验层，非服务层）。

回归：`days` 曾写成 `Literal[15, 30, ...]`。pydantic v2 不把 query string `"45"` 强转成
int 再匹配 Literal，于是 `?days=45` 直接 422 —— 前端每个窗口选择都会挂，而直测 handler
的测试完全看不出来。这里用 TestClient 走真实解析路径，钉住「固定档位 + 字符串可解析」。
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import deps
from app.api.v1 import lifecycle as api

_LIFECYCLE = {
    "as_of": None,
    "direction": "up",
    "window": {"days": 45, "start": None, "end": None, "samples": 0},
}
_PREMIUM = {
    "as_of": None,
    "window": {"days": 120, "start": None, "end": None, "samples": 0},
}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    async def fake_lifecycle(db: Any, **kw: Any) -> dict[str, Any]:
        return {**_LIFECYCLE, "window": {**_LIFECYCLE["window"], "days": kw["days"]}}

    async def fake_premium(db: Any, cache: Any, *, days: int) -> dict[str, Any]:
        return {**_PREMIUM, "window": {**_PREMIUM["window"], "days": days}}

    monkeypatch.setattr(api.lifecycle_read_service, "get_lifecycle", fake_lifecycle)
    monkeypatch.setattr(api.premium_stats_service, "get_premium_stats", fake_premium)

    app = FastAPI()
    app.include_router(api.router)

    async def fake_db() -> AsyncGenerator[None, None]:
        yield None

    async def fake_cache() -> AsyncGenerator[None, None]:
        yield None

    app.dependency_overrides[deps.get_db] = fake_db
    app.dependency_overrides[deps.get_cache] = fake_cache
    return TestClient(app)


def test_lifecycle_days_query_string_is_parsed(client: TestClient) -> None:
    response = client.get("/market/limit-up/lifecycle?days=45")
    assert response.status_code == 200, response.text
    assert response.json()["window"]["days"] == 45


def test_premium_days_query_string_is_parsed(client: TestClient) -> None:
    response = client.get("/market/limit-up/premium-stats?days=120")
    assert response.status_code == 200, response.text
    assert response.json()["window"]["days"] == 120


def test_lifecycle_days_outside_fixed_choices_is_422(client: TestClient) -> None:
    response = client.get("/market/limit-up/lifecycle?days=44")
    assert response.status_code == 422
