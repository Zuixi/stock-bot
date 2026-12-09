import type { ReactNode } from "react";
import { ErrorBoundary } from "@/shared/ui";

export interface SentimentSectionGuardProps {
  title: string;
  resetKey?: string;
  children: ReactNode;
}

/** Card-level error isolation reusing shared ErrorBoundary with a compact inline fallback. */
export function SentimentSectionGuard({ title, resetKey, children }: SentimentSectionGuardProps) {
  return (
    <ErrorBoundary
      resetKey={resetKey}
      fallback={(error, reset) => (
        <section className="sent-error-card" role="alert">
          <div className="sent-error-card__head">
            <strong className="sent-error-card__title">{title} 渲染异常</strong>
            <button type="button" className="sent-audit-btn" onClick={reset}>
              重试
            </button>
          </div>
          <p className="sent-error-card__msg">
            {error.message || "该模块渲染时发生异常，其余模块不受影响。"}
          </p>
        </section>
      )}
    >
      {children}
    </ErrorBoundary>
  );
}
