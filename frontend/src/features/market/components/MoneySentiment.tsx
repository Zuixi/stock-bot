import { MarketMoneyflowContent } from "./MarketMoneyflowCard";
import "./marketCommon.css";

export function MoneySentiment() {
  return (
    <div className="money-sentiment">
      <div className="money-sentiment__sub">
        <span>大盘资金流</span>
        <span className="money-sentiment__note">沪深两市 · 近30日</span>
      </div>
      <MarketMoneyflowContent />
    </div>
  );
}
