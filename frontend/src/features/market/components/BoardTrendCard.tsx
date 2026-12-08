import { Alert, Space, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { SectionCard } from "@/shared/ui";
import { fetchSectorTrends, type SectorTrendPoint } from "@/shared/api/sectorTrends";

/** 趋势窗口与上榜口径：与后端默认的「近 60 个完整交易日 × 主力净流入 Top-50」对齐。 */
const TREND_DAYS = 60;
const TREND_TOP_N = 50;

const EMPTY_TEXT = `该板块近 ${TREND_DAYS} 个交易日未进主力净流入 Top-${TREND_TOP_N}，暂无趋势画像`;

/**
 * 板块涨停家数迷你序列：手写 SVG 折线，不引 ECharts。
 *
 * 一张详情页里为一条 60 点序列挂 canvas 实例不划算；而 `null` 的点必须**断开**成独立
 * 折线段——缺日 ≠ 0 家涨停，把它当成 0 画成谷底就是伪造数据。段与段之间不插值补洞。
 */
function LuSparkline({ series }: { series: SectorTrendPoint[] }) {
  const valid = series.filter(
    (point): point is SectorTrendPoint & { lu_count: number } =>
      point.lu_count != null && Number.isFinite(point.lu_count)
  );
  const min = Math.min(...valid.map((point) => point.lu_count));
  const max = Math.max(...valid.map((point) => point.lu_count));
  const span = max - min || 1;
  const WIDTH = 300;
  const HEIGHT = 40;
  const PAD = 4;
  const lastIndex = series.length - 1;
  // x 按**原始下标**铺满窗口：断点处留空，而不是把缺日压缩掉（压缩会让空档消失、看着像连续）。
  const x = (index: number) => (lastIndex <= 0 ? WIDTH / 2 : (index / lastIndex) * (WIDTH - PAD * 2) + PAD);
  const y = (value: number) => HEIGHT - PAD - ((value - min) / span) * (HEIGHT - PAD * 2);
  // 坐标不是「展示用数字格式」（门禁 check-data-display 的 toFixed 探针严格按文本匹配）：
  // 这里只把浮点裁到两位小数控制 path 体积，避免把坐标处理误读成页面手写数值格式化。
  const coord = (value: number) => Math.round(value * 100) / 100;

  const segments: string[] = [];
  let current: string[] = [];
  series.forEach((point, index) => {
    if (point.lu_count == null || !Number.isFinite(point.lu_count)) {
      if (current.length) segments.push(current.join(" "));
      current = [];
      return;
    }
    current.push(`${coord(x(index))},${coord(y(point.lu_count))}`);
  });
  if (current.length) segments.push(current.join(" "));

  return (
    <svg
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      width="100%"
      height={HEIGHT}
      preserveAspectRatio="none"
      role="img"
      aria-label={`板块涨停家数（近 ${TREND_DAYS} 个交易日）`}
      style={{ display: "block", color: "inherit" }}
    >
      {segments.map((points, index) => (
        <polyline
          key={index}
          points={points}
          fill="none"
          stroke="currentColor"
          strokeWidth={1.5}
          strokeLinecap="round"
          strokeLinejoin="round"
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </svg>
  );
}

/**
 * 概念板块详情页「板块趋势」卡（`GET /market/sector-trends?dimension=concept`）。
 *
 * 失败只在本卡内自兜底（`Alert` 不重试、不伪造曲线）：页面的 KPI / 梯队 / 成分三块各走
 * 自己的查询，趋势源挂了不该把整页拖成错误态。
 * `boardCode` 不在 `boards[]` 里时给**诚实空态**——不上调 `top_n` 硬凑进榜，
 * 那会把「没进 Top-50」偷换成「排在 50 名开外但仍有画像」的假数据。
 */
export function BoardTrendCard({ boardCode }: { boardCode: string }) {
  const trends = useQuery({
    queryKey: ["sector-trends", "concept", TREND_DAYS, TREND_TOP_N],
    queryFn: () =>
      fetchSectorTrends({ dimension: "concept", days: TREND_DAYS, top_n: TREND_TOP_N }),
    // 服务端 Redis 缓存 300s，前端 staleTime 对齐：同一时间窗内重复进入详情页不必再打一次。
    staleTime: 300_000,
    retry: false,
  });

  if (trends.isError) {
    return (
      <SectionCard title={`板块趋势（近 ${TREND_DAYS} 个交易日）`}>
        <Alert
          type="error"
          showIcon
          message="板块趋势加载失败"
          description={trends.error instanceof Error ? trends.error.message : undefined}
        />
      </SectionCard>
    );
  }

  const data = trends.data;
  const board = data?.boards.find((item) => item.board_code === boardCode);

  if (data && !board) {
    return (
      <SectionCard title={`板块趋势（近 ${TREND_DAYS} 个交易日）`}>
        <Typography.Text type="secondary">{EMPTY_TEXT}</Typography.Text>
      </SectionCard>
    );
  }

  // 首屏请求中：保留卡壳（无 asof、无空态文案），避免整块「闪现」。
  if (!data || !board) {
    return (
      <SectionCard title={`板块趋势（近 ${TREND_DAYS} 个交易日）`}>
        <Typography.Text type="secondary">加载中…</Typography.Text>
      </SectionCard>
    );
  }

  const flowText =
    board.streak_inflow > 0
      ? `连续净流入 ${board.streak_inflow} 天`
      : board.streak_outflow > 0
        ? `连续净流出 ${board.streak_outflow} 天`
        : "无连续净流入/流出方向";
  // 涨停家数只在「成分按时点还原」时才是板块口径的真值；否则序列为空/不可信，不画。
  const showSparkline =
    data.lu_count_source === "point_in_time_membership" &&
    board.series.some((point) => point.lu_count != null);

  return (
    <SectionCard title={`板块趋势（近 ${TREND_DAYS} 个交易日）`} asof={data.as_of}>
      <Space direction="vertical" size={8} style={{ width: "100%" }}>
        <Space size={16} wrap>
          <Typography.Text>连续上榜 {board.streak_on_top_n} 天</Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            口径：当日主力净流入 Top-{data.top_n}
          </Typography.Text>
        </Space>
        <Space size={16} wrap>
          <Typography.Text>{flowText}</Typography.Text>
          <Typography.Text>窗口内龙头更替 {data.leader_change_count} 次</Typography.Text>
          <Typography.Text>
            窗口完整日 {data.window.samples} / 观测日 {data.window.observed_days}
          </Typography.Text>
        </Space>

        {showSparkline ? (
          <Space direction="vertical" size={4} style={{ width: "100%" }}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {/* 「涨停家数走势」而非「板内涨停家数」：后者与 KPI 瓦片「板内涨停」构成
                  `getByText` 子串双命中（conceptBoard e2e strict violation 实测），改前缀避让。 */}
              涨停家数走势（缺日断开，不按 0 家补）
            </Typography.Text>
            <LuSparkline series={board.series} />
          </Space>
        ) : null}

        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          成分按时点还原（point_in_time）· 缺完整日 {data.missing_days.length} 个不参与统计
        </Typography.Text>
      </Space>
    </SectionCard>
  );
}
