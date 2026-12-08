import { useState } from "react";
import type { MouseEvent } from "react";
import { Alert, Empty, Segmented, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Link, useNavigate } from "react-router-dom";
import type {
  HeatStockCellStatus,
  HeatStockHistory,
  HeatStockRow,
} from "@/shared/api/limitUp";
import "./HeatStockMatrix.css";

interface Props {
  data: HeatStockHistory | null | undefined;
  loading: boolean;
  error: boolean;
  days: number;
  minStreak: number;
  onDaysChange: (days: number) => void;
  onMinStreakChange: (value: number) => void;
}

/** 窗口天数档位（后端 `ge=5, le=60`；这里只给有意义的读法）。 */
const DAY_OPTIONS = [10, 20, 30, 60];

/** 连板阈值档位：`0` = 全部（含仅炸板、从未封板的票）。 */
const MIN_STREAK_OPTIONS: Array<{ label: string; value: number }> = [
  { label: "≥2板", value: 2 },
  { label: "≥1板", value: 1 },
  { label: "全部", value: 0 },
];

/**
 * 预设排序：`hot` = 今日最热（按**当前**连板高度）、`space` = 空间板（按**窗口内最高**板）。
 * 它只决定表格"默认按哪列排"，列头的手动排序仍然生效（受控 `sortOrder` + `onChange` 回写），
 * 否则就成了一个既不能点又不说明的开关。
 */
type PresetSort = "hot" | "space";
type SortKey = "stock" | "heat";
type SortOrder = "ascend" | "descend" | null;

const PRESET_OPTIONS: Array<{ label: string; value: PresetSort }> = [
  { label: "今日最热", value: "hot" },
  { label: "空间板", value: "space" },
];

/** 预设 → 列 + 方向（一律降序：热度/板高都是"越大越热"）。 */
function presetSort(preset: PresetSort): { key: SortKey; order: SortOrder } {
  return { key: preset === "hot" ? "stock" : "heat", order: "descend" };
}

/**
 * 单元格状态 → 文本。**必须**保持可读文本：只用底色传达状态对色觉障碍读者等于没信息。
 * `none` 用中点而不是空白，避免"空白"被读成"停牌"（图例也这么写）。
 */
const CELL_TEXT: Record<HeatStockCellStatus, string> = {
  limit_up: "",
  broken: "炸",
  dropped: "断",
  none: "·",
};

/**
 * 连板高度 → 热度档（1-4，≥4 归 h4；背景 alpha 随板高加深）。夹取公式就地内联读不出
 * "为什么是 4 档"，故留名；三处调用（class / 文本 / title）共用同一档位。
 */
function heatLevel(streak: number | null): number {
  return Math.min(Math.max(streak ?? 1, 1), 4);
}


/** 当前状态徽标：与单元格同一套语义（`炸`/`断`/`—`），连板票直接给高度。 */
function statusBadge(row: HeatStockRow) {
  if (row.currentStatus === "limit_up") {
    return <span className="heat-matrix__badge heat-matrix__badge--up">{row.currentStreak}板</span>;
  }
  if (row.currentStatus === "broken") {
    return <span className="heat-matrix__badge heat-matrix__badge--warn">炸</span>;
  }
  if (row.currentStatus === "dropped") {
    return <span className="heat-matrix__badge heat-matrix__badge--muted">断</span>;
  }
  return <span className="heat-matrix__badge heat-matrix__badge--muted">—</span>;
}

/**
 * 窗口热度摘要。三态，**不把"没封住"折算成 0 板**：
 * - `boards > 0`：`N板 · 涨停N次 · 炸N次`（可比较的板高）；
 * - `boards === 0 && brokenDays > 0`：`仅炸板`（窗口内一次都没封住，板高无从谈高低）；
 * - `boards === 0 && brokenDays === 0`：`—`（窗口内无任何封板/炸板记录，缺失 ≠ 0）。
 */
function heatSummary(row: HeatStockRow) {
  if (row.boards === 0) {
    return row.brokenDays > 0 ? (
      <span
        className="heat-matrix__heat heat-matrix__heat--unsealed"
        title={`窗口内炸板 ${row.brokenDays} 次、从未封板`}
      >
        仅炸板
      </span>
    ) : (
      <span className="heat-matrix__heat" title="窗口内无封板记录">
        —
      </span>
    );
  }
  return (
    <span className="heat-matrix__heat">
      {`${row.maxStreak}板 · 涨停${row.boards}次 · 炸${row.brokenDays}次`}
    </span>
  );
}

/**
 * 热度股追踪：行=股票，列=交易日（短线生态的"这只票最近怎么走的"读面）。
 *
 * 数据纪律（与后端同口径，前端**只渲染**）：
 * - `dates` 只含实际有事实的交易日：窗口有缺口时后端给 `degradedReason="facts_gap"` +
 *   `missingDates`，这里画警告条，**不补空列**（补列 = 断言"那天没人涨停"）。
 * - `window.days != window.samples`（历史不足）时给一行说明，不插值。
 * - 单元格 `streak=null` 渲染空白/符号，绝不回落 `0板`。
 *
 * 本卡是 `/market?tab=lifecycle` 分区的第一张卡（逐日矩阵），其下依次是
 * 异动流 / 生命周期 / 次日表现 / 我的关注。
 */
export function HeatStockMatrix({
  data,
  loading,
  error,
  days,
  minStreak,
  onDaysChange,
  onMinStreakChange,
}: Props) {
  const navigate = useNavigate();
  const [preset, setPreset] = useState<PresetSort>("hot");
  const [sort, setSort] = useState<{ key: SortKey; order: SortOrder }>(() => presetSort("hot"));

  const dates = data?.dates ?? [];
  const rows = data?.rows ?? [];
  const degradedReason = data?.degradedReason ?? null;
  const missingDates = data?.missingDates ?? [];
  const total = data?.total ?? 0;
  const truncated = Boolean(data?.truncated);
  const samples = data?.window.samples ?? 0;
  const windowShort = data != null && data.window.days !== samples;

  const columns: ColumnsType<HeatStockRow> = [
    {
      title: "股票",
      key: "stock",
      fixed: "left",
      width: 190,
      sorter: (a, b) => a.currentStreak - b.currentStreak,
      sortOrder: sort.key === "stock" ? sort.order : null,
      render: (_, row) => (
        <div className="heat-matrix__stock">
          <span className="heat-matrix__stock-head">
            {statusBadge(row)}
            {/* 名称保持真实链接：中键新开/右键复制地址是读榜单的常态动作 */}
            <Link
              to={`/company/${row.symbol}`}
              className="heat-matrix__name"
              title={`${row.name} ${row.symbol}`}
            >
              {row.name}
            </Link>
          </span>
          <span className="heat-matrix__symbol num">{row.symbol}</span>
        </div>
      ),
    },
    {
      title: "窗口热度",
      key: "heat",
      width: 120,
      sorter: (a, b) => a.maxStreak - b.maxStreak,
      sortOrder: sort.key === "heat" ? sort.order : null,
      render: (_, row) => heatSummary(row),
    },
    ...dates.map((date, i) => ({
      title: date.slice(5),
      key: date,
      width: 48,
      align: "center" as const,
      render: (_: unknown, row: HeatStockRow) => {
        const cell = row.cells[i] ?? { status: "none" as const, streak: null };
        const modifier =
          cell.status === "limit_up"
            ? `heat-cell--lu${heatLevel(cell.streak)}`
            : `heat-cell--${cell.status}`;
        const title =
          cell.status === "limit_up"
            ? `${date} · 涨停 ${cell.streak ?? 1} 板`
            : cell.status === "broken"
              ? `${date} · 炸板`
              : cell.status === "dropped"
                ? `${date} · 断板`
                : `${date} · 未上榜`;
        return (
          <span className={`heat-cell ${modifier}`} title={title}>
            {cell.status === "limit_up" ? (cell.streak ?? "") : CELL_TEXT[cell.status]}
          </span>
        );
      },
    })),
  ];

  // 行点击 = 打开个股页；行内的真实链接/按钮自己处理（不抢它们的点击语义）。
  const onRowClick = (row: HeatStockRow) => (event: MouseEvent<HTMLElement>) => {
    if ((event.target as HTMLElement).closest("a, button")) return;
    navigate(`/company/${row.symbol}`);
  };

  const controls = (
    <div className="heat-matrix__controls">
      <Segmented<number>
        size="small"
        value={days}
        onChange={(v) => onDaysChange(v)}
        options={DAY_OPTIONS.map((d) => ({ label: `${d}D`, value: d }))}
      />
      <Segmented<number>
        size="small"
        value={minStreak}
        onChange={(v) => onMinStreakChange(v)}
        options={MIN_STREAK_OPTIONS}
      />
      <Segmented<PresetSort>
        size="small"
        value={preset}
        onChange={(v) => {
          setPreset(v);
          setSort(presetSort(v));
        }}
        options={PRESET_OPTIONS}
      />
      <span className="heat-matrix__caliber">
        {data
          ? `日频 · 盘后更新 · ${samples} 个交易日 · ${total} 只达标`
          : "日频 · 盘后更新"}
      </span>
    </div>
  );

  // 首帧：留表格壳 + loading，不渲染「暂无数据」（否则加载时会闪一次空态）。
  const firstLoad = loading && !data;

  return (
    <div className="heat-matrix" data-testid="heat-stock-matrix">
      {controls}
      {error ? (
        <Alert type="error" showIcon message="热度股数据暂不可得" />
      ) : null}
      {!error && degradedReason === "facts_gap" ? (
        <Alert
          type="warning"
          showIcon
          message={`该窗口有 ${missingDates.length} 个交易日缺个股涨停事实`}
          description="空白不代表未涨停；先运行回补脚本补齐。"
        />
      ) : null}
      {!error && truncated ? (
        <Alert
          type="info"
          showIcon
          message={`仅展示前 ${rows.length} / 共 ${total} 只；缩小窗口或提高阈值`}
        />
      ) : null}
      {!error && windowShort ? (
        <div className="heat-matrix__note">
          {`请求 ${data?.window.days} 日，实际 ${samples} 日（历史不足，不插值）`}
        </div>
      ) : null}

      {firstLoad ? (
        <Table<HeatStockRow>
          rowKey="symbol"
          size="small"
          loading
          dataSource={[]}
          columns={columns}
          pagination={false}
        />
      ) : error ? null : degradedReason === "no_fact_rows" || dates.length === 0 ? (
        <Empty description="该窗口暂无个股涨停事实（先运行回补脚本）" />
      ) : rows.length === 0 ? (
        <Empty description="当前筛选下无连板股" />
      ) : (
        <Table<HeatStockRow>
          rowKey="symbol"
          size="small"
          dataSource={rows}
          columns={columns}
          scroll={{ x: 310 + dates.length * 48 }}
          pagination={{ pageSize: 20, hideOnSinglePage: true, showSizeChanger: false }}
          onChange={(_, __, sorter) => {
            if (Array.isArray(sorter)) return;
            const key = sorter.columnKey;
            if (key !== "stock" && key !== "heat") return;
            setSort({ key, order: sorter.order ?? null });
          }}
          onRow={(row) => ({ className: "heat-matrix__row", onClick: onRowClick(row) })}
        />
      )}

      <div className="heat-matrix__legend">
        数字=连板高度 · 炸=炸板 · 断=昨日涨停今日断板 · ·=未上榜（空白不等于停牌）
      </div>
    </div>
  );
}
