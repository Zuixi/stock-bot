import { Tag, Typography } from "antd";
import { useLocation, useParams, useSearchParams } from "react-router-dom";
import { roadmapOf, type RoadmapStatus } from "@/shared/config/module-roadmap";
import "./PlaceholderNotice.css";

const STATUS_COLOR: Record<RoadmapStatus, string> = { 接入中: "gold", 规划中: "default" };

function ParamSelfProof() {
  const { pathname } = useLocation();
  const params = useParams();
  const [searchParams] = useSearchParams();
  const q = [...searchParams.entries()];
  const p = Object.entries(params).filter(([, v]) => v);
  if (!q.length && !p.length) return null;
  return (
    <div className="placeholder-params">
      当前路径：<code data-testid="placeholder-pathname">{pathname}</code>
      {p.length > 0 && <> 路径参数：{p.map(([k, v]) => <code key={k} style={{ marginInlineStart: 6 }}>{k}={v}</code>)}</>}
      {q.length > 0 && <> 查询参数：{q.map(([k, v]) => <code key={k} style={{ marginInlineStart: 6 }}>{k}={v}</code>)}</>}
    </div>
  );
}

export function PlaceholderNotice({ title, hint, path }: { title: string; hint?: string; path?: string }) {
  const roadmap = path ? roadmapOf(path) : undefined;
  return (
    <div data-testid="placeholder-route-params" style={{ textAlign: "left" }}>
      <div style={{ textAlign: "center" }}>
        <Typography.Text strong>规划中</Typography.Text>
        <div>
          <Typography.Text type="secondary">
            {hint ?? `${title}模块尚未落地，页面结构已就位（本页为占位路由，无 404）。`}
          </Typography.Text>
        </div>
      </div>
      {roadmap && (
        <div className="placeholder-roadmap" data-testid="placeholder-roadmap">
          <div className="placeholder-roadmap__requires">
            <span className="placeholder-roadmap__requires-label">这个模块需要什么数据</span>
            <span>{roadmap.requires}</span>
          </div>
          <ul className="placeholder-roadmap__grid" data-roadmap-count={roadmap.items.length}>
            {roadmap.items.map((item) => (
              <li key={item.name} className="placeholder-roadmap__item" data-roadmap-item={item.name} data-roadmap-status={item.status}>
                <div className="placeholder-roadmap__head">
                  <span className="placeholder-roadmap__name">{item.name}</span>
                  <Tag color={STATUS_COLOR[item.status]} style={{ marginInlineEnd: 0, fontSize: 11, lineHeight: "16px", padding: "0 6px" }}>{item.status}</Tag>
                </div>
                <div className="placeholder-roadmap__needs num">{item.needs}</div>
              </li>
            ))}
          </ul>
          <div className="placeholder-roadmap__foot">
            图例：<b>接入中</b> = 数据管道已存在、正在对齐口径；<b>规划中</b> = 依赖上游模块先说，<b>不作为任何时间承诺</b>（本页是路线图骨架，不是排期表）。
          </div>
        </div>
      )}
      <ParamSelfProof />
    </div>
  );
}
