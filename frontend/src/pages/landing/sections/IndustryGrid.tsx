import { Link } from "react-router-dom";
import { SectionCard } from "@/shared/ui";
import { SwIndustryGrid } from "@/features/market/components/SwIndustryGrid";

/** 申万 31 行业全景卡片（landing id="industry"）：与上方行情台统一卡片语言 */
export function IndustryGrid() {
  return (
    <SectionCard
      id="industry"
      title="申万 31 行业全景"
      moreHref="/market/industry"
      moreText="行业中心"
      note="色阶深浅对应官方成分股数量，点击进入行业下钻"
    >
      <SwIndustryGrid fallback="行业版图暂不可用——申万 31 个一级行业（农林牧渔、基础化工、机械设备、医药生物、电子……）免登录公开，请稍后重试" />
      <div className="landing-industry-footnote">
        <span>深度行业投研示例：生猪养殖 → </span>
        <Link to="/industry">猪智投工作台 ›</Link>
      </div>
    </SectionCard>
  );
}
