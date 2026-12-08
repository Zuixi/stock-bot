import { Button } from "antd";
import { ArrowRightOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { useAuthStore } from "@/features/auth/store";

interface Props {
  testId?: string;
  size?: "middle" | "large";
}

/**
 * 宣传页统一主 CTA：已登录「进入工作台」→ /market，未登录「登录」→ /login。
 * 会话探测（isAuthReady）完成前隐藏文字，避免登录用户看到错标签闪现，按钮位保留防布局跳动。
 */
export function CtaButton({ testId, size = "middle" }: Props) {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const ready = useAuthStore((s) => s.isAuthReady);
  const navigate = useNavigate();
  const to = isAuthenticated ? "/market" : "/login";

  return (
    <Button
      type="primary"
      size={size}
      data-testid={testId}
      icon={<ArrowRightOutlined />}
      iconPosition="end"
      style={ready ? undefined : { visibility: "hidden" }}
      onClick={() => navigate(to)}
    >
      {isAuthenticated ? "进入工作台" : "登录"}
    </Button>
  );
}
