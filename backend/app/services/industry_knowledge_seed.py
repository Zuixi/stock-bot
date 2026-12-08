"""P6 知识库内容种子（猪智投）：机构图谱 / 数据权威性原则 / 行业思维导图。"""

from __future__ import annotations

from typing import Any

# 格式：name|group|tier|desc|url（url 可空）
_ORG_TABLE = """
农业农村部|官方|official|产能最终基准：能繁母猪存栏（月度环比）、规模以上屠宰量；全国农产品批发市场价格信息系统的猪肉批发价为官方价格口径|http://www.moa.gov.cn
国家发展改革委|官方|official|猪粮比官方口径（周度）与过度下跌/上涨预警分级发布，收储/投放政策主责部门|https://www.ndrc.gov.cn
国家统计局|官方|official|能繁母猪存栏季度末绝对数、生猪存栏/出栏量与猪肉产量，长周期对比基准|https://data.stats.gov.cn
海关总署|官方|official|猪肉及杂碎月度进口量 —— 猪价高位时的重要边际供给变量|http://www.customs.gov.cn
大连商品交易所|官方|official|生猪期货（LH）挂牌交易所：合约规则、交割质量标准与结算基准价的权威出处|http://www.dce.com.cn
中国畜牧业协会猪业分会|协会|official|每月转载五部门“全国生猪产品数据”（能繁环比等），HTML 规范易解析，为本项目协会自动采集源（pig.caaa.cn）|https://pig.caaa.cn
中国饲料工业协会|协会|official|饲料产量月度数据：猪料产量指向存栏消耗，玉米/豆粕需求侧的交叉验证|https://www.chinafeed.org.cn
AKShare|数据平台|highfreq|开源财经数据接口库：生意社/搜猪现货、新浪期货 LH 主力等，L1 免费自动层主力|https://akshare.akfamily.xyz
TuShare|数据平台|highfreq|股票行情/估值（daily_basic）、ETF（fund_daily）与可转债（cb_daily）日线，标的分析与行情面数据管道|https://tushare.pro
生意社|数据平台|highfreq|生猪/玉米/豆粕现货日度报价（100ppi），价格类指标的免费主源|https://www.100ppi.com
涌益咨询|数据平台|highfreq|周度能繁存栏、出栏体重、样本点养殖利润等高频产能调研（L4 付费，万元级/年起）|
Mysteel（上海钢联）|数据平台|highfreq|高频产能与价格调研数据（L4 付费），行业信息差的主要来源之一|
卓创资讯|数据平台|highfreq|高频产能调研数据（L4 付费），与涌益/Mysteel 互为交叉验证|
DCE 生猪期货（LH）|期货|official|2021-01 上市；主力连续反映市场对未来供需的预期，与现货的价差（基差）是周期情绪温度计|http://www.dce.com.cn
""".strip()  # noqa: E501


def _parse_orgs() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ln in _ORG_TABLE.splitlines():
        n, g, t, d, u = ln.split("|")
        rows.append({"name": n, "group": g, "tier": t, "desc": d, "urls": [u] if u else []})
    return rows


PIG_ORG_PAYLOADS: list[dict[str, Any]] = _parse_orgs()

PIG_PRINCIPLE_PAYLOAD: dict[str, Any] = {
    "title": "数据权威性使用原则",
    "items": [
        "产能以农业农村部为最终基准：能繁母猪存栏等产能指标多源分歧时，以农业农村部口径定案",
        "价格以发改委/农业农村部为官方基准：猪粮比周度官方值可校准自算口径",
        "高频数据仅作边际参考：生意社/搜猪等市场化高频报价用于跟踪边际变化，不作为基准",
        "同一指标至少两源对比：多源并存分 source 存储，读路径按 registry 源优先级裁决",
        "口径差异显性化：双口径（月度环比 vs 季度末绝对数）、自算与官方口径差异须在 UI 以徽章/提示标注",  # noqa: E501
    ],
}

_MINDMAP_TABLE = """
供给|能繁母猪存栏（10 个月时滞）|生猪出栏量 / 猪肉产量|规模以上屠宰量|效率：MSY / PSY / 料肉比
需求|猪肉批发价（消费端）|进口：猪肉及杂碎|替代蛋白（禽 / 牛羊肉）
成本|玉米价格|豆粕价格|行业平均完全成本|猪粮比（盈亏核心）
政策|产能调控（保有量锚 3750）|收储 / 投放|环保与防疫
金融|生猪期货 LH（远期预期）|头均市值（跨周期估值锚）|标的：成分股 / 畜牧ETF / 可转债
""".strip()

PIG_MINDMAP_PAYLOAD: dict[str, Any] = {
    "name": "生猪养殖投研",
    "children": [
        {"name": parts[0], "children": [{"name": x} for x in parts[1:]]}
        for parts in (ln.split("|") for ln in _MINDMAP_TABLE.splitlines())
    ],
}

_GROUP_ORDER = {"官方": 0, "协会": 1, "数据平台": 2, "期货": 3}


def build_pig_knowledge_rows() -> list[dict[str, Any]]:
    def _row(kind: str, payload: dict[str, Any], sort: int) -> dict[str, Any]:
        return {"industry_key": "pig", "kind": kind, "payload": payload, "sort": sort}

    orgs = [
        _row("org", p, _GROUP_ORDER.get(p["group"], 9) * 100 + i)
        for i, p in enumerate(PIG_ORG_PAYLOADS)
    ]
    return [
        *orgs,
        _row("principle", PIG_PRINCIPLE_PAYLOAD, 1000),
        _row("mindmap", PIG_MINDMAP_PAYLOAD, 1000),
    ]
