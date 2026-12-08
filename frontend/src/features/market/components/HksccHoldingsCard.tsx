import { Card, Spin, Tag, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchNorthboundHoldings } from "@/shared/api/marketData";
import { DeltaText, FreshnessNote } from "@/shared/ui";
import "./HksccHoldingsCard.css";

const STALE_TIME = 10 * 60 * 1000;
const INT_FMT = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 0 });
const DEC_FMT = new Intl.NumberFormat("zh-CN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/**
 * 香港中央结算有限公司持仓（陆股通名义持有人季度持仓）。
 * 遵循 Ruling 19：明确标注「名义持有人汇总账户 · 陆股通季度持仓」。
 */
export function HksccHoldingsCard() {
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({
    queryKey: ["market", "northbound-holdings", 8],
    queryFn: () => fetchNorthboundHoldings(8),
    staleTime: STALE_TIME,
  });

  const holdings = data?.topHoldings ?? [];
  const industries = data?.topIndustries ?? [];

  return (
    <Card
      title="香港中央结算有限公司持仓"
      size="small"
      extra={
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          陆股通季度持仓
        </Typography.Text>
      }
    >
      <Spin spinning={isLoading}>
        <FreshnessNote asOf={data?.asOf} />
        <Typography.Text type="secondary" className="hkscc-note">
          {data?.caliberNote ??
            "名义持有人汇总账户（陆股通季度持仓，季末后第 5 个北向交易日披露）"}
        </Typography.Text>

        {industries.length > 0 ? (
          <div className="hkscc-industries">
            {industries.slice(0, 5).map((ind) => (
              <Tag key={ind.industry} style={{ marginInlineEnd: 0, fontSize: 11 }}>
                {ind.industry}
                {ind.marketValueYi != null ? ` ${INT_FMT.format(ind.marketValueYi)}亿` : ` ${ind.stockCount}只`}
              </Tag>
            ))}
          </div>
        ) : null}

        {holdings.length > 0 ? (
          <div className="hkscc-table-wrap">
            <table className="hkscc-table">
              <thead>
                <tr>
                  <th>标的</th>
                  <th>行业</th>
                  <th className="num">持仓市值/股数</th>
                  <th className="num">持股比</th>
                  <th className="num">环比</th>
                </tr>
              </thead>
              <tbody>
                {holdings.map((row) => (
                  <tr
                    key={row.tsCode}
                    className="hkscc-table__row"
                    onClick={() => navigate(`/stock/${row.symbol}`)}
                  >
                    <td>
                      <span className="hkscc-table__name">{row.name}</span>
                      <span className="hkscc-table__code num">{row.symbol}</span>
                    </td>
                    <td className="hkscc-table__ind">{row.industry}</td>
                    <td className="num">
                      {row.marketValueYi != null
                        ? `${DEC_FMT.format(row.marketValueYi)}亿`
                        : `${INT_FMT.format(row.sharesWan)}万股`}
                    </td>
                    <td className="num">
                      {row.ratioPct != null ? `${DEC_FMT.format(row.ratioPct)}%` : "—"}
                    </td>
                    <td className="num">
                      <DeltaText value={row.qoqPct} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : !isLoading ? (
          <div className="hkscc-empty">
            暂无季度持仓快照（待季度持仓任务落库后自动展示）
          </div>
        ) : null}
      </Spin>
    </Card>
  );
}
