import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { Button, Result, Space, Spin } from "antd";
import { useAuth } from "../context";
import { useAuthStore } from "../store";

interface RequireAuthProps {
  children: React.ReactNode;
  roles?: string[];
  permissions?: string[];
}

const forbidden = (subTitle: string) => (
  <Result
    status="403"
    title="403"
    subTitle={subTitle}
    extra={<Button type="primary" onClick={() => window.history.back()}>返回上一页</Button>}
  />
);

export function RequireAuth({ children, roles, permissions }: RequireAuthProps) {
  const { pathname, search } = useLocation();
  const { isAuthenticated, isAuthReady, sessionError, retrySession } = useAuth();
  const { hasRole, hasPermission } = useAuthStore();

  if (!isAuthReady) {
    return (
      <div style={{ display: "flex", justifyContent: "center", alignItems: "center", height: "50vh" }}>
        <Spin size="large" tip="正在验证身份..." />
      </div>
    );
  }
  if (!isAuthenticated && sessionError) {
    return (
      <Result
        status="warning"
        title="无法确认登录状态"
        subTitle="网络或服务暂时不可用，请稍后重试。"
        extra={
          <Space>
            <Button type="primary" onClick={retrySession}>重试</Button>
            <Button onClick={() => window.location.assign("/login")}>重新登录</Button>
          </Space>
        }
      />
    );
  }
  if (!isAuthenticated) return <Navigate to={`/login?returnTo=${encodeURIComponent(pathname + search)}`} replace />;
  if (roles?.length && !hasRole(roles)) return forbidden("抱歉，您暂无访问该资源的权限。");
  if (permissions?.length && !hasPermission(permissions)) return forbidden("抱歉，您缺少必要的操作权限。");
  return <>{children}</>;
}
