import { useParams, useNavigate, Link } from "react-router-dom";
import { Typography, Result, Button, Divider, Descriptions, Space, Spin, Breadcrumb } from "antd";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeftOutlined } from "@ant-design/icons";
import { ChangeText } from "@/shared/ui";
import { formatAsOf } from "@/shared/ui/date";
import { KlineChart } from "@/shared/ui/kline";
import { fetchGlobalIndices } from "@/shared/api/marketData";
import { fetchIndexKline, fetchMarketIndices } from "@/shared/api/market";

interface IndexDetail {
  code: string;
  tsCode: string;
  name: string;
  value: number | null;
  change: number | null;
  changePercent: number | null;
  exchange: string;
  asof: string;
}

export default function IndexDetailPage() {
  const { tsCode } = useParams<{ tsCode: string }>();
  const navigate = useNavigate();

  const { data: indices = [], isLoading } = useQuery({ queryKey: ["market", "indices"], queryFn: fetchMarketIndices, staleTime: 5 * 60_000 });
  const { data: globalCards = [], isLoading: isGlobalLoading } = useQuery({ queryKey: ["market", "global-indices"], queryFn: fetchGlobalIndices, staleTime: 60_000 });

  const found = indices.find((idx) => idx.tsCode === tsCode);
  const card = found ? undefined : globalCards.find((c) => c.tsCode === tsCode);
  const index: IndexDetail | undefined = found ?? (card && {
    code: card.tsCode.split(".")[0], tsCode: card.tsCode, name: card.name,
    value: card.price ?? null, change: card.change ?? null, changePercent: card.pctChange ?? null,
    exchange: "Global", asof: card.updatedAt,
  });

  if (isLoading || isGlobalLoading) return <div style={{ display: "flex", justifyContent: "center", padding: "64px 0" }}><Spin size="large" /></div>;
  if (!index) {
    return (
      <Result status="404" title="未找到该指数" subTitle={`指数代码 ${tsCode ?? ""} 不存在或暂无数据`}
        extra={<Button type="primary" onClick={() => navigate("/market")}>返回市场</Button>} />
    );
  }

  return (
    <div>
      <Breadcrumb style={{ marginBottom: 8 }} items={[{ title: <Link to="/market">市场</Link> }, { title: index.name }]} />
      <Space align="center" size={12} style={{ marginBottom: 16 }}>
        <Button type="text" icon={<ArrowLeftOutlined />} onClick={() => navigate("/market")} />
        <div>
          <Space align="center" size={8}>
            <Typography.Title level={3} style={{ margin: 0 }}>{index.name}</Typography.Title>
            <Typography.Text type="secondary" style={{ fontFamily: "monospace" }}>{index.tsCode}</Typography.Text>
          </Space>
          <div style={{ marginTop: 4, display: "flex", alignItems: "baseline", gap: 16 }}>
            <span style={{ fontSize: 28, fontWeight: 700, color: index.value == null ? "var(--text-secondary)" : undefined }}>
              {index.value == null ? "—" : index.value.toLocaleString("zh-CN", { minimumFractionDigits: 2 })}
            </span>
            <ChangeText value={index.change} suffix="" style={{ fontSize: 16 }} />
            <ChangeText value={index.changePercent} style={{ fontSize: 16 }} />
          </div>
          {index.value == null && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              该标的暂无可用行情（既无实时快照也无日线），故不显示数值；行情源接入后会自动出现。
            </Typography.Text>
          )}
        </div>
      </Space>

      <Descriptions size="small" column={3} style={{ marginBottom: 8 }}>
        <Descriptions.Item label="数据截至">{formatAsOf(index.asof)}</Descriptions.Item>
      </Descriptions>
      <Divider style={{ margin: "16px 0" }} />
      {tsCode && <KlineChart title="指数历史行情" queryKey={`index-kline-${tsCode}`} fetcher={(days) => fetchIndexKline(tsCode, days)} />}
      <Divider style={{ margin: "16px 0" }} />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        本页数据仅供参考，不构成投资建议。数据来源可能存在延迟，请以交易所实时数据为准。
      </Typography.Text>
    </div>
  );
}
