import { useState } from "react";
import type { ReactNode } from "react";
import { Alert, Empty, Segmented, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { fetchLifecycle } from "@/shared/api/lifecycle";
import type {
  LifecycleAgeBucket,
  LifecycleDirection,
  LifecycleEpisode,
  LifecycleSort,
  LifecycleStage,
} from "@/shared/api/lifecycle";
import { NumberText } from "@/shared/ui";
import "./LifecycleTable.css";

/**
 * 「生命周期」表：**一只股票的一轮热门期**（episode），不是当日快照。
 *
 * 与轮次抽屉里的单股矩阵分工：矩阵回答"这只票最近每天怎么走的"（逐日格子），
 * 本表回答"这一轮从哪天开始、热了几天、现在凉到哪一步"（episode 折叠）。
 *
 * 三条数据纪律（与后端 `lifecycle_core` 同口径，前端**只渲染**）：
 * 1. `age` 是**交易日**计数（末个涨停交易日之后过了几个交易日，0 = 今天还在板），
 *    不是自然日 —— 所以文案必须写「日」而不是「天前」。
 * 2. **缺失 ≠ 0**：`sealTimeFirst` / `sealRatioLatest` 为 `null` 一律写 `待增强`
 *    并给 `title` 说明"该交易日未取到封板明细"；`0.0%` 在短线语境里是反向信号，
 *    比空白更有害（历史行为 A 类增强数据，恒 NULL 是常态而非异常）。
 * 3. `window.samples`（实际有事实的交易日）与 `window.days`（请求窗口）不等时
 *    如实报缺口，不补行、不插值。
 */

/** 窗口档位（后端 `days` 为交易日数）。 */
const DAY_OPTIONS = [15, 30, 45, 60, 90];

const SORT_OPTIONS: Array<{ label: string; value: LifecycleSort }> = [
  { label: "今日最热", value: "hot" },
  { label: "空间板", value: "space" },
  { label: "退潮中", value: "fade" },
  { label: "新晋", value: "new" },
];

/** 排序预设的中文名，footer 的「按 X 排序」与控件共用这一份，避免两处各写一次。 */
const SORT_LABEL: Record<LifecycleSort, string> = {
  hot: "今日最热",
  space: "空间板",
  fade: "退潮中",
  new: "新晋",
};

type StageFilter = LifecycleStage | "all";

/**
 * 阶段筛选只开放四档 + 全部：`silent`（沉默）仍会出现在"全部"里（它也是本轮的事实），
 * 但没人会主动筛"沉默"——那是"已经没戏"的同义词，给按钮只是噪声。
 */
const STAGE_OPTIONS: Array<{ label: string; value: StageFilter }> = [
  { label: "全部", value: "all" },
  { label: "首板", value: "first" },
  { label: "连板", value: "board" },
  { label: "炸板", value: "broken" },
  { label: "断板", value: "dropped" },
];

const MIN_BOARDS_OPTIONS: Array<{ label: string; value: number }> = [
  { label: "≥1板", value: 1 },
  { label: "≥2板", value: 2 },
  { label: "≥3板", value: 3 },
];

/** 阶段 = 末个交易日的处境（后端 `_stage`）：封住(连板/首板) / 炸板 / 断板 / 沉默。 */
const STAGE_TEXT: Record<LifecycleStage, string> = {
  first: "首板",
  board: "连板",
  broken: "炸板",
  dropped: "断板",
  silent: "沉默",
};

const SEAL_MISSING_HINT = "该交易日未取到封板明细（历史行为 EOD 增强 A 类数据）";

/** 封板时刻：后端给 `HH:MM:SS`，表格只要 `HH:MM`。 */
function SealTimeCell({ value }: { value: string | null }) {
  if (value == null) {
    return (
      <span className="lifecycle-missing" title={SEAL_MISSING_HINT}>
        待增强
      </span>
    );
  }
  return (
    <span className="num" title="本轮首次封板时刻（窗口内最早的一次）">
      {value.slice(0, 5)}
    </span>
  );
}

/** 封单比 = 封单额 / 流通市值（后端算好，前端不再除一次）。 */
function SealRatioCell({ value }: { value: number | null }) {
  if (value == null) {
    return (
      <span className="lifecycle-missing" title={SEAL_MISSING_HINT}>
        待增强
      </span>
    );
  }
  return (
    <span title="封单额 / 流通市值（最近一次涨停日）">
      <NumberText value={value * 100} precision={1} />%
    </span>
  );
}

/**
 * 年龄分布条：横条宽度 = `count / max(count)`（**相对**最大值，不是占总数比例）。
 *
 * 为什么相对最大值：分桶是「年龄梯队」而非「市场份额」，用总数做分母时
 * 尾部的 31日+ 会被压成 1px 的线，读不出"还有一批老票没退干净"。
 * 条形只是辅助，`count` 始终以文本给出 —— 去掉颜色也能读。
 */
function AgeBuckets({ buckets }: { buckets: LifecycleAgeBucket[] }) {
  const max = Math.max(1, ...buckets.map((b) => b.count));
  return (
    <div className="lifecycle-buckets" role="group" aria-label="年龄分布（交易日）">
      {buckets.map((bucket) => (
        <div
          key={bucket.key}
          className="lifecycle-bucket"
          data-testid={`lifecycle-bucket-${bucket.key}`}
          title={`${bucket.label}：${bucket.count} 只`}
        >
          <span className="lifecycle-bucket__label">{bucket.label}</span>
          <span className="lifecycle-bucket__track" aria-hidden="true">
            <span
              className="lifecycle-bucket__bar"
              style={{ width: `${Math.round((bucket.count / max) * 100)}%` }}
            />
          </span>
          <span className="lifecycle-bucket__count num">{bucket.count}</span>
        </div>
      ))}
    </div>
  );
}

export function LifecycleTable({
  direction,
  onOpen,
}: {
  direction: LifecycleDirection;
  onOpen: (episode: LifecycleEpisode) => void;
}) {
  const [days, setDays] = useState(45);
  const [sort, setSort] = useState<LifecycleSort>("hot");
  const [stage, setStage] = useState<StageFilter>("all");
  const [minBoards, setMinBoards] = useState(1);

  // 轮询节奏固定 120s（生命周期是日频事实，60s staleTime 只防同屏重复请求）；
  // `placeholderData` 让切档位时保留上一份数据，避免每点一次筛选就闪一次空态。
  const { data, isError, isFetching, isPending } = useQuery({
    queryKey: ["market", "limit-up-lifecycle", direction, days, sort, stage, minBoards],
    queryFn: () => fetchLifecycle({ days, sort, stage, minBoards, direction }),
    staleTime: 60_000,
    refetchInterval: 120_000,
    placeholderData: keepPreviousData,
  });

  const episodes = data?.episodes ?? [];
  const buckets = data?.buckets ?? [];
  const total = data?.total ?? 0;
  const noFacts = data?.degradedReason === "no_fact_rows";
  // `window.samples` = 实际有事实的交易日数；差值就是缺口。`facts_gap` 时才用它说话。
  const gapDays =
    data?.degradedReason === "facts_gap" ? data.window.days - data.window.samples : 0;

  const firstLoad = data == null && (isPending || isFetching);

  const columns: ColumnsType<LifecycleEpisode> = [
    {
      title: "股票",
      key: "stock",
      fixed: "left",
      width: 200,
      render: (_, row) => (
        <div className="lifecycle-stock">
          <span className="lifecycle-stock__top">
            <span className={`lifecycle-badge lifecycle-badge--${row.stage}`}>
              {STAGE_TEXT[row.stage]}
            </span>
            <span className="lifecycle-stock__name">{row.name}</span>
          </span>
          <span className="lifecycle-stock__symbol num">{row.symbol}</span>
        </div>
      ),
    },
    {
      title: "本轮",
      key: "round",
      width: 260,
      render: (_, row) => (
        <div className="lifecycle-round">
          <span className="lifecycle-round__text num">
            {`${row.boards}板 / 持续${row.days}日 / 年龄${row.age}日`}
          </span>
          {row.stillHot ? <span className="lifecycle-round__chip">今天仍在</span> : null}
        </div>
      ),
    },
    {
      title: "封板",
      key: "sealTime",
      width: 88,
      render: (_, row) => <SealTimeCell value={row.sealTimeFirst} />,
    },
    {
      title: "封单比",
      key: "sealRatio",
      width: 88,
      align: "right",
      render: (_, row) => <SealRatioCell value={row.sealRatioLatest} />,
    },
    {
      title: "最高板",
      key: "maxStreak",
      width: 110,
      align: "right",
      render: (_, row) => (
        <div className="lifecycle-max">
          <span className="lifecycle-max__value num">{`${row.maxStreak}板`}</span>
          {row.brokenDays > 0 ? (
            <span className="lifecycle-max__broken" title="本轮炸板天数">{`炸${row.brokenDays}`}</span>
          ) : null}
        </div>
      ),
    },
  ];

  const tableProps = {
    rowKey: "episodeId",
    size: "small" as const,
    columns,
    scroll: { x: 820 },
    pagination: { pageSize: 20, hideOnSinglePage: true, showSizeChanger: false },
  };

  let body: ReactNode;
  if (firstLoad) {
    // 首帧只留表格壳 + loading：先渲染 Empty 会闪一次"暂无数据"，那是最容易误报的假信号。
    body = <Table<LifecycleEpisode> {...tableProps} loading dataSource={[]} />;
  } else if (isError) {
    body = <Alert type="error" showIcon message="生命周期数据暂不可得" />;
  } else if (noFacts) {
    body = <Empty description="该窗口暂无涨停事实（先运行回补脚本）" />;
  } else if (episodes.length === 0) {
    body = <Empty description="当前筛选下没有符合条件的标的" />;
  } else {
    body = (
      <Table<LifecycleEpisode>
        {...tableProps}
        dataSource={episodes}
        onRow={(record) => ({
          onClick: () => onOpen(record),
          style: { cursor: "pointer" },
        })}
      />
    );
  }

  return (
    <div className="lifecycle-table" data-testid="lifecycle-table">
      <div className="lifecycle-table__controls">
        <Segmented<number>
          size="small"
          value={days}
          onChange={setDays}
          options={DAY_OPTIONS.map((d) => ({ label: `${d}D`, value: d }))}
        />
        <Segmented<LifecycleSort>
          size="small"
          value={sort}
          onChange={setSort}
          options={SORT_OPTIONS}
        />
        <Segmented<StageFilter>
          size="small"
          value={stage}
          onChange={setStage}
          options={STAGE_OPTIONS}
        />
        <Segmented<number>
          size="small"
          value={minBoards}
          onChange={setMinBoards}
          options={MIN_BOARDS_OPTIONS}
        />
      </div>

      {!noFacts && buckets.length > 0 ? <AgeBuckets buckets={buckets} /> : null}

      {!isError && gapDays > 0 ? (
        <Alert
          type="warning"
          showIcon
          message={`该窗口有 ${gapDays} 个交易日缺事实`}
          description="缺口里的「没上榜」不可推断为「没涨停」；先运行回补脚本补齐。"
        />
      ) : null}

      {body}

      {data != null ? (
        <div className="lifecycle-table__footer">
          <span>{`显示 ${episodes.length} / ${total} 只（按${SORT_LABEL[sort]}排序）`}</span>
          {total > episodes.length ? (
            <span className="lifecycle-table__hint">缩小窗口或提高板数阈值</span>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
