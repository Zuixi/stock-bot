"""Unit tests for FastAPI runtime hardening: ORJSON, GZip, timing, ReadDbDep, concurrency."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.responses import ORJSONResponse
from httpx import ASGITransport, AsyncClient

from app import main as main_mod
from app.api import deps
from app.core import database


async def test_health_uses_orjson_and_process_time_header() -> None:
    app = main_mod.create_app()
    assert app.router.default_response_class is ORJSONResponse

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/health")

    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    proc_ms = resp.headers.get("X-Process-Time-Ms")
    assert proc_ms is not None
    assert float(proc_ms) >= 0.0


async def test_gzip_compresses_large_json_response() -> None:
    app = main_mod.create_app()

    @app.get("/_test/large")
    async def _large() -> dict[str, list[str]]:
        return {"items": ["stock-bot-payload-" + ("x" * 48) for _ in range(60)]}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/_test/large", headers={"Accept-Encoding": "gzip"})

    assert resp.status_code == 200
    assert resp.headers.get("content-encoding") == "gzip"
    assert len(resp.content) > 2048
    assert resp.num_bytes_downloaded < len(resp.content)


async def test_slow_request_emits_warning_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(main_mod, "_SLOW_REQUEST_THRESHOLD_MS", 10.0)
    app = main_mod.create_app()

    @app.get("/_test/slow")
    async def _slow() -> dict[str, bool]:
        await asyncio.sleep(0.03)
        return {"slow": True}

    with caplog.at_level(logging.WARNING, logger=main_mod.__name__):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/_test/slow")

    assert resp.status_code == 200
    assert float(resp.headers["X-Process-Time-Ms"]) >= 10.0
    assert any(
        "slow request: GET /_test/slow" in rec.message and "status=200" in rec.message
        for rec in caplog.records
    )


async def test_get_read_db_does_not_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeSession:
        def __init__(self) -> None:
            self.commits = 0
            self.rollbacks = 0

        async def commit(self) -> None:
            self.commits += 1

        async def rollback(self) -> None:
            self.rollbacks += 1

    class _FakeFactory:
        def __init__(self, sess: _FakeSession) -> None:
            self._sess = sess

        async def __aenter__(self) -> _FakeSession:
            return self._sess

        async def __aexit__(self, *_exc: Any) -> None:
            return None

    fake_ok = _FakeSession()
    monkeypatch.setattr(database, "async_session_factory", lambda: _FakeFactory(fake_ok))

    seen: list[Any] = []
    async for s in database.get_read_db():
        seen.append(s)

    assert seen == [fake_ok]
    assert fake_ok.commits == 0
    assert fake_ok.rollbacks == 1

    fake_err = _FakeSession()
    monkeypatch.setattr(database, "async_session_factory", lambda: _FakeFactory(fake_err))

    cm = asynccontextmanager(database.get_read_db)
    with pytest.raises(RuntimeError, match="boom"):
        async with cm() as s:
            assert s is fake_err
            raise RuntimeError("boom")

    assert fake_err.commits == 0
    assert fake_err.rollbacks == 1


async def test_limit_concurrency_caps_active_executions() -> None:
    deps._CONCURRENCY_SEMAPHORES.pop("test_gate", None)
    app = FastAPI()
    active = 0
    max_active = 0

    @app.get("/_test/gated", dependencies=[deps.limit_concurrency("test_gate", 2)])
    async def _gated() -> dict[str, bool]:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        try:
            await asyncio.sleep(0.03)
        finally:
            active -= 1
        return {"ok": True}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            responses = await asyncio.gather(*(client.get("/_test/gated") for _ in range(6)))

        assert all(r.status_code == 200 for r in responses)
        assert max_active == 2
        assert active == 0
    finally:
        deps._CONCURRENCY_SEMAPHORES.pop("test_gate", None)
