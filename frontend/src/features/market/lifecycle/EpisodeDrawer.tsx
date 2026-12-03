import type { ReactNode } from "react";
import { Drawer } from "antd";
import type { LifecycleEpisode } from "@/shared/api/lifecycle";
import { NumberText, formatCnDate, useIsNarrowViewport } from "@/shared/ui";
import { WatchButton } from "./WatchButton";
import "./LifecycleTable.css";

/**
 * 单股一轮热门期的详情抽屉：口径说明 + 本轮关键字段。
 *
 * 逐日矩阵**只留在** `/market?tab=lifecycle` 的首卡（「热度股追踪」）一处：抽屉里再画一条
 * 45 日窄条既看不清"这只票怎么走的"，又让同一份事实有两处不同尺度的读法。
 *
 * 数据纪律：缺失值统一走 `missing()`（文案 + 悬停说明），**不**回落 `0` / `--`。
 */

const SEAL_MISSING_HINT = "该交易日未取到封板明细（历史行为 EOD 增强 A 类数据）";

interface Field {
  label: string;
  /** 该字段的口径（一句话），渲染成 `title` —— 悬停可解释，不占版面。 */
  hint: string;
  value: ReactNode;
}

/** 缺失值统一形态：文案 + 说明，绝不回落 0 / `--`。 */
function missing(hint: string) {
  return (
    <span className="lifecycle-missing" title={hint}>
      待增强
    </span>
  );
}

export function EpisodeDrawer({
  episode,
  open,
  onClose,
}: {
  episode: LifecycleEpisode | null;
  open: boolean;
  onClose: () => void;
}) {
  const narrow = useIsNarrowViewport();

  if (episode == null) {
    // `open` 由调用点与 `episode` 一起置位；这里兜住"有 open 无 episode"的一帧，
    // 直接不给内容比渲染半张空表更诚实。
    return (
      <Drawer
        open={open}
        onClose={onClose}
        width={narrow ? "100%" : 420}
        rootClassName="lifecycle-drawer"
        title="轮次详情"
      />
    );
  }

  const fields: Field[] = [
    {
      label: "首板日",
      hint: "本轮热门期第一个交易日的日期",
      value: formatCnDate(episode.startDate),
    },
    {
      label: "末板日",
      hint: "本轮热门期最后一个有事实的交易日",
      value: formatCnDate(episode.endDate),
    },
    {
      label: "持续交易日",
      hint: "本轮区间内的交易日数（含炸板/断板回调日）",
      value: `${episode.days} 日`,
    },
    {
      label: "涨停次数",
      hint: "本轮区间内收盘涨停的交易日数",
      value: `${episode.boards} 次`,
    },
    {
      label: "最高连板",
      hint: "本轮区间内最高的连续涨停板数",
      value: `${episode.maxStreak} 板`,
    },
    {
      label: "炸板日",
      hint: "盘中封住后打开、收盘未封的交易日数",
      value: `${episode.brokenDays} 日`,
    },
    {
      label: "断板日",
      hint: "昨日涨停、今日收盘未封的交易日数",
      value: `${episode.droppedDays} 日`,
    },
    {
      label: "年龄",
      hint: "末个涨停交易日之后经过的交易日数（0 = 今天仍在板）",
      value: `${episode.age} 个交易日`,
    },
    {
      label: "封板最早",
      hint: "本轮最早的一次封板时刻（HH:MM）",
      value:
        episode.sealTimeFirst == null
          ? missing(SEAL_MISSING_HINT)
          : episode.sealTimeFirst.slice(0, 5),
    },
    {
      label: "封单比",
      hint: "最近一次涨停日的封单额 / 流通市值",
      value:
        episode.sealRatioLatest == null ? (
          missing(SEAL_MISSING_HINT)
        ) : (
          <>
            <NumberText value={episode.sealRatioLatest * 100} precision={1} />%
          </>
        ),
    },
    {
      label: "累计炸板次数",
      hint: "本轮区间内盘中开板次数之和（上游没给则缺省，不是 0）",
      value:
        episode.breakCountTotal == null
          ? missing("该轮未取到炸板次数明细")
          : `${episode.breakCountTotal} 次`,
    },
  ];

  return (
    <Drawer
      open={open}
      onClose={onClose}
      width={narrow ? "100%" : 420}
      destroyOnClose
      rootClassName="lifecycle-drawer"
      title={
        <div className="lifecycle-drawer__title">
          <span className="lifecycle-drawer__title-main">
            {episode.name}
            <span className="lifecycle-drawer__symbol num">{episode.symbol}</span>
          </span>
          <span className="lifecycle-drawer__episode num">{episode.episodeId}</span>
        </div>
      }
      footer={
        <div className="lifecycle-drawer__footer">
          <WatchButton symbol={episode.symbol} />
          <span className="lifecycle-drawer__footer-note">加入自选后可在「我的自选」跟踪</span>
        </div>
      }
    >
      <div className="lifecycle-drawer__body" data-testid="episode-drawer">
        <dl className="lifecycle-kv">
          {fields.map((field) => (
            <div className="lifecycle-kv__item" key={field.label} title={field.hint}>
              <dt className="lifecycle-kv__label">{field.label}</dt>
              <dd className="lifecycle-kv__value num">{field.value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Drawer>
  );
}
