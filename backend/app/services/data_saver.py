"""原始 API 数据按日分区原子落盘 JSONL 及当日回放服务。"""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from app.services.universe_ingest import AnyDict

logger = logging.getLogger(__name__)
_DEFAULT_BASE_DIR = Path(__file__).parents[2] / "data"


def _ser(v: Any) -> Any:
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if hasattr(v, "item"):
        return v.item()
    return v.isoformat() if isinstance(v, (pd.Timestamp, datetime)) else str(v)


class DataSaver:
    """Persist raw DataFrames as JSONL files under a date-partitioned directory tree."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir or _DEFAULT_BASE_DIR

    def _day_dir(self, api_name: str, day: str | None) -> Path:
        return self.base_dir / api_name / (day or f"{datetime.now(UTC):%Y-%m-%d}")

    def _sorted_files(self, api_name: str, day: str | None) -> list[Path]:
        d = self._day_dir(api_name, day)
        return (
            sorted(d.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
            if d.is_dir()
            else []
        )

    async def save_dataframe(
        self, api_name: str, df: pd.DataFrame, params: AnyDict, *, exchange: str = ""
    ) -> Path:
        return await asyncio.to_thread(self._save_sync, api_name, df, params, exchange=exchange)

    def _save_sync(
        self, api_name: str, df: pd.DataFrame, params: AnyDict, *, exchange: str = ""
    ) -> Path:
        now = datetime.now(UTC)
        ts = now.strftime("%Y%m%d_%H%M%S")
        tag = f"{exchange}_{ts}" if exchange else ts
        d = self.base_dir / api_name / f"{now:%Y-%m-%d}"
        d.mkdir(parents=True, exist_ok=True)
        target = d / f"{tag}.jsonl"
        m1 = {"__meta__": True, "api": api_name, "params": {k: str(v) for k, v in params.items()}}
        meta = {**m1, "exchange": exchange, "fetched_at": now.isoformat(), "record_count": len(df)}
        fd, tmp_str = tempfile.mkstemp(dir=str(d), prefix=f".{tag}_", suffix=".tmp")
        tmp = Path(tmp_str)
        try:
            with open(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(meta, ensure_ascii=False) + "\n")
                for rec in df.to_dict("records"):
                    row = {k: _ser(v) for k, v in rec.items()}
                    fh.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            tmp.replace(target)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        logger.info(f"Saved {len(df)} rows to {target} (api={api_name}, exchange={exchange})")
        return target

    async def load_dataframe(
        self, api_name: str, params: AnyDict | None = None, *, day: str | None = None
    ) -> pd.DataFrame | None:
        return await asyncio.to_thread(self._load_sync, api_name, params, day)

    def latest_raw_path_sync(self, api_name: str, *, day: str | None = None) -> Path | None:
        files = self._sorted_files(api_name, day)
        return files[0] if files else None

    async def latest_raw_path(self, api_name: str, *, day: str | None = None) -> Path | None:
        return self.latest_raw_path_sync(api_name, day=day)

    def _load_sync(
        self, api_name: str, params: AnyDict | None, day: str | None
    ) -> pd.DataFrame | None:
        wanted = {k: str(v) for k, v in (params or {}).items()}
        for path in self._sorted_files(api_name, day):
            try:
                meta, rows = {}, []
                with path.open("r", encoding="utf-8") as fh:
                    for i, line in enumerate(fh):
                        if not (line := line.strip()):
                            continue
                        p = json.loads(line)
                        if i == 0 and isinstance(p, dict) and p.get("__meta__"):
                            meta = p
                        elif isinstance(p, dict):
                            rows.append(p)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                logger.warning(f"Unusable raw JSONL {path}: {exc}")
                continue
            fp = {str(k): str(v) for k, v in (meta.get("params") or {}).items()}
            if meta.get("api") in (None, api_name) and all(
                fp.get(k) == v for k, v in wanted.items()
            ):
                return pd.DataFrame(rows)
        return None
