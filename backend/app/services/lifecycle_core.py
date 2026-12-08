"""生命周期（episode）纯函数核心——无 IO、无时钟、无 DB 依赖。

把 `market_limit_up_stock_daily` 的逐日事实折叠成"一段热门期"（episode）与当日异动分组。
**方向无关**：下跌方向调用方只需把 `is_lu` / `is_zb` / `prev_is_lu` 三个字段换成跌停
等价物，本模块不出现"涨停/跌停"字样。

口径约定（与 `limit_up_repo.list_limit_up_stock_facts_in_range` 对齐）：

- `circ_mv` 单位是**万元**，换算成元要 × 10 000；缺失（None）不得当 0 用。
- `seal_time` / `seal_fund` / `break_count` 的 None 表示"上游没给"，不是"没发生"。
- `dates` 是**升序的真实交易日**（已剔除周末与节假日），所以相邻下标即相邻交易日：
  "差 1" 是连续，"差 >1" 才是断档。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

AGE_BUCKETS: tuple[tuple[str, str, int, int], ...] = (
    ("0-3d", "0-3日", 0, 3),
    ("4-7d", "4-7日", 4, 7),
    ("8-15d", "8-15日", 8, 15),
    ("16-30d", "16-30日", 16, 30),
    ("31d+", "31日以上", 31, 10**9),
)

SORTS = ("hot", "space", "fade", "new")

#: `hot` 预设的阶段名次：**今天还在板上的先看**，炸板次之（还有戏），断板再次，沉默最后。
#: 只按封板时间排会把"今天已经断板"的票顶到"今天 3 连板"前面（同为 09:25 封板时），
#: 那对短线选手是错的信号。
_STAGE_RANK = {"board": 0, "first": 1, "broken": 2, "dropped": 3, "silent": 4}

# 当日异动分组的固定顺序（也用于"全 0 计数"的空结果）。
_MOVER_GROUPS = ("space", "promoted", "first", "revived", "broken", "dropped")


@dataclass(frozen=True, slots=True)
class Episode:
    """一只股票的一轮热门期（连续交易日区间，允许区间内有断板/回调日）。"""

    symbol: str
    name: str
    start_date: date
    end_date: date
    days: int
    boards: int
    broken_days: int
    dropped_days: int
    max_streak: int
    stage: str
    still_hot: bool
    age: int
    seal_time_first: str | None
    seal_fund_latest: float | None
    seal_ratio_latest: float | None
    break_count_total: int | None

    @property
    def episode_id(self) -> str:
        return f"{self.symbol}:{self.start_date.isoformat()}"

    def as_dict(self) -> dict[str, Any]:
        """JSON 安全的扁平结构（日期 → ISO 字符串，数值保持 int / float）。"""
        return {
            "episode_id": self.episode_id,
            "symbol": self.symbol,
            "name": self.name,
            "start_date": self.start_date.isoformat(),
            "end_date": self.end_date.isoformat(),
            "days": self.days,
            "boards": self.boards,
            "broken_days": self.broken_days,
            "dropped_days": self.dropped_days,
            "max_streak": self.max_streak,
            "stage": self.stage,
            "still_hot": self.still_hot,
            "age": self.age,
            "seal_time_first": self.seal_time_first,
            "seal_fund_latest": self.seal_fund_latest,
            "seal_ratio_latest": self.seal_ratio_latest,
            "break_count_total": self.break_count_total,
        }


def seal_ratio(seal_fund: Any, circ_mv: Any) -> float | None:
    """封单额 / 流通市值（`circ_mv` 是万元，先 ×10 000 换成元）。

    任一缺失或流通市值为 0 → None。**缺失绝不返回 0**（0 是"封单占比为零"的真实值）。
    """
    if seal_fund is None or circ_mv is None:
        return None
    mv = float(circ_mv)
    if mv == 0:
        return None
    return float(seal_fund) / (mv * 10000)


def _streak(fact: dict[str, Any]) -> int:
    value = fact.get("streak")
    return int(value) if value is not None else 0


def _stage(fact: dict[str, Any]) -> str:
    streak = _streak(fact)
    if fact.get("is_lu"):
        return "board" if streak >= 2 else "first"
    if fact.get("is_zb"):
        return "broken"
    if fact.get("prev_is_lu"):
        return "dropped"
    return "silent"


def _make_episode(run: list[dict[str, Any]], index: dict[date, int], last_date: date) -> Episode:
    first, last = run[0], run[-1]
    lu_facts = [f for f in run if f.get("is_lu")]
    seal_times = [f["seal_time"] for f in lu_facts if f.get("seal_time") is not None]
    last_lu = lu_facts[-1] if lu_facts else None
    seal_fund_latest = (
        float(last_lu["seal_fund"]) if last_lu and last_lu.get("seal_fund") is not None else None
    )
    seal_ratio_latest = (
        seal_ratio(last_lu.get("seal_fund"), last_lu.get("circ_mv")) if last_lu else None
    )
    break_counts = [f["break_count"] for f in run if f.get("break_count") is not None]
    end_date = last["trade_date"]
    last_index = index[last_date]
    return Episode(
        symbol=str(first["symbol"]),
        name=str(first.get("name") or first["symbol"]),
        start_date=first["trade_date"],
        end_date=end_date,
        days=len(run),
        boards=len(lu_facts),
        broken_days=sum(1 for f in run if f.get("is_zb")),
        dropped_days=sum(
            1 for f in run if not f.get("is_lu") and not f.get("is_zb") and f.get("prev_is_lu")
        ),
        max_streak=max((_streak(f) for f in lu_facts), default=0),
        stage=_stage(last),
        still_hot=end_date == last_date,
        age=last_index - index[end_date],
        seal_time_first=min(seal_times) if seal_times else None,
        seal_fund_latest=seal_fund_latest,
        seal_ratio_latest=seal_ratio_latest,
        break_count_total=sum(break_counts) if break_counts else None,
    )


def build_episodes(facts: list[dict[str, Any]], dates: list[date]) -> list[Episode]:
    """按交易日下标连续性切分 episode（断 1 个交易日即开新的一段）。"""
    if not dates:
        return []
    index = {d: i for i, d in enumerate(dates)}
    last_date = dates[-1]

    by_symbol: dict[str, list[dict[str, Any]]] = {}
    for fact in facts:
        d = fact.get("trade_date")
        if d not in index:
            continue
        by_symbol.setdefault(str(fact["symbol"]), []).append(fact)

    episodes: list[Episode] = []
    for symbol in sorted(by_symbol):
        rows = sorted(by_symbol[symbol], key=lambda f: index[f["trade_date"]])
        run: list[dict[str, Any]] = []
        prev_pos: int | None = None
        for fact in rows:
            pos = index[fact["trade_date"]]
            if prev_pos is not None and pos - prev_pos != 1:
                episodes.append(_make_episode(run, index, last_date))
                run = []
            run.append(fact)
            prev_pos = pos
        if run:
            episodes.append(_make_episode(run, index, last_date))
    return episodes


def _asc_none_last(value: Any) -> tuple[int, Any]:
    return (1, 0) if value is None else (0, value)


def _desc_none_last(value: Any) -> tuple[int, Any]:
    return (1, 0) if value is None else (0, -value)


def sort_episodes(episodes: list[Episode], sort: str) -> list[Episode]:
    """四种预设排序，全部以 `symbol` 收尾，保证输出完全确定。"""
    if sort not in SORTS:
        raise ValueError(f"unknown sort: {sort!r}")

    if sort == "hot":

        def key(e: Episode) -> tuple[Any, ...]:
            return (
                _STAGE_RANK.get(e.stage, 9),
                0 if e.still_hot else 1,
                _asc_none_last(e.seal_time_first),
                _desc_none_last(e.seal_ratio_latest),
                -e.max_streak,
                e.symbol,
            )
    elif sort == "space":

        def key(e: Episode) -> tuple[Any, ...]:
            return (-e.max_streak, -e.boards, -e.start_date.toordinal(), e.symbol)
    elif sort == "fade":

        def key(e: Episode) -> tuple[Any, ...]:
            return (-e.age, -e.max_streak, e.symbol)
    else:  # "new"

        def key(e: Episode) -> tuple[Any, ...]:
            return (-e.start_date.toordinal(), -e.boards, e.symbol)

    return sorted(episodes, key=key)


def build_age_buckets(episodes: list[Episode]) -> list[dict[str, Any]]:
    """按 `AGE_BUCKETS` 固定顺序分桶；0 也返回（UI 不跳列）。"""
    return [
        {
            "key": key,
            "label": label,
            "count": sum(1 for e in episodes if lo <= e.age <= hi),
        }
        for key, label, lo, hi in AGE_BUCKETS
    ]


def _prev_streak(
    fact: dict[str, Any],
    group: str,
    prev_date: date | None,
    streak_by_day: dict[tuple[str, date], int],
) -> int | None:
    streak = _streak(fact)
    if fact.get("is_lu") and streak >= 2:
        return streak - 1
    if group == "dropped":
        key = (str(fact["symbol"]), prev_date) if prev_date is not None else None
        if key is not None and key in streak_by_day:
            return streak_by_day[key]
        return streak
    return None


def _mover_item(
    fact: dict[str, Any],
    group: str,
    prev_date: date | None,
    streak_by_day: dict[tuple[str, date], int],
) -> dict[str, Any]:
    return {
        "symbol": str(fact["symbol"]),
        "name": str(fact.get("name") or fact["symbol"]),
        "streak": _streak(fact),
        "seal_time": fact.get("seal_time"),
        "seal_ratio": seal_ratio(fact.get("seal_fund"), fact.get("circ_mv")),
        "prev_streak": _prev_streak(fact, group, prev_date, streak_by_day),
    }


def _empty_movers() -> dict[str, Any]:
    return {
        "counts": {name: 0 for name in _MOVER_GROUPS},
        "groups": {name: [] for name in _MOVER_GROUPS},
    }


def diff_movers(facts: list[dict[str, Any]], dates: list[date], *, limit: int = 40) -> dict:
    """当日异动分组（首板/晋级/空间/反包/炸板/断板），每组独立截断。"""
    if not dates:
        return _empty_movers()
    last = dates[-1]
    index = {d: i for i, d in enumerate(dates)}
    prev_date = dates[index[last] - 1] if index[last] > 0 else None

    earlier_lu = {
        str(f["symbol"])
        for f in facts
        if f.get("is_lu") and f.get("trade_date") is not None and f["trade_date"] < last
    }
    streak_by_day: dict[tuple[str, date], int] = {
        (str(f["symbol"]), f["trade_date"]): _streak(f)
        for f in facts
        if f.get("trade_date") == prev_date
    }

    buckets: dict[str, list[dict[str, Any]]] = {name: [] for name in _MOVER_GROUPS}
    for fact in facts:
        if fact.get("trade_date") != last:
            continue
        symbol = str(fact["symbol"])
        streak = _streak(fact)
        if fact.get("is_lu") and streak >= 4:
            group = "space"
        elif fact.get("is_lu") and streak >= 2:
            group = "promoted"
        elif fact.get("is_lu") and streak == 1 and symbol not in earlier_lu:
            group = "first"
        elif fact.get("is_lu") and streak == 1:
            group = "revived"
        elif fact.get("is_zb"):
            group = "broken"
        elif not fact.get("is_lu") and not fact.get("is_zb") and fact.get("prev_is_lu"):
            group = "dropped"
        else:
            continue
        buckets[group].append(_mover_item(fact, group, prev_date, streak_by_day))

    def hot_key(item: dict[str, Any]) -> tuple[Any, ...]:
        return (
            -item["streak"],
            _asc_none_last(item["seal_time"]),
            _desc_none_last(item["seal_ratio"]),
            item["symbol"],
        )

    buckets["space"].sort(key=hot_key)
    buckets["promoted"].sort(key=hot_key)
    buckets["first"].sort(key=hot_key)
    buckets["revived"].sort(key=hot_key)
    buckets["broken"].sort(key=lambda i: (_asc_none_last(i["seal_time"]), i["symbol"]))
    buckets["dropped"].sort(key=lambda i: (_desc_none_last(i["prev_streak"]), i["symbol"]))

    cap = max(limit, 0)
    return {
        "counts": {name: len(buckets[name]) for name in _MOVER_GROUPS},
        "groups": {name: buckets[name][:cap] for name in _MOVER_GROUPS},
    }
