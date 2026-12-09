import type { ReactNode } from "react";
import { Alert, Button } from "antd";
import { ErrorBoundary } from "@/shared/ui";

export interface RiskSectionGuardProps {
  title: string;
  resetKey?: string;
  children: ReactNode;
}

/** Card-level error isolation reusing shared ErrorBoundary with a compact inline fallback. */
export function RiskSectionGuard({ title, resetKey, children }: RiskSectionGuardProps) {
  return (
    <ErrorBoundary
      resetKey={resetKey}
      fallback={(error, reset) => (
        <section className="rk-panel" role="alert">
          <Alert
            type="error"
            showIcon
            message={`${title} 渲染异常`}
            description={error.message || "该模块渲染时发生异常，其余风控模块不受影响。"}
            action={
              <Button size="small" onClick={reset}>
                重试
              </Button>
            }
          />
        </section>
      )}
    >
      {children}
    </ErrorBoundary>
  );
}
