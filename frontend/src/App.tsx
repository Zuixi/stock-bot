import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, useLocation } from "react-router-dom";
import { AppRouter } from "@/app/router";
import { routePatternKey } from "@/app/router/routeKey";
import { buildAntdTheme } from "@/app/theme";
import { ThemeProvider, useTheme } from "@/app/theme-context";
import { AuthProvider } from "@/features/auth";
import { ApiError } from "@/shared/api/client";
import { ErrorBoundary } from "@/shared/ui/ErrorBoundary";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: (failureCount, error) => !(error instanceof ApiError && (error.status === 401 || error.status === 403)) && failureCount < 1,
      refetchOnWindowFocus: false,
    },
  },
});

function RouteErrorBoundary({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  // 用 resetKey 而非 React key：路由切换时重置已捕获异常，但绝不卸载重建 AppRouter / MainLayout 壳体
  return <ErrorBoundary resetKey={routePatternKey(pathname)}>{children}</ErrorBoundary>;
}

function RootProviders() {
  const { mode } = useTheme();
  return (
    <ConfigProvider locale={zhCN} theme={buildAntdTheme(mode)}>
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <BrowserRouter>
            <RouteErrorBoundary><AppRouter /></RouteErrorBoundary>
          </BrowserRouter>
        </AuthProvider>
      </QueryClientProvider>
    </ConfigProvider>
  );
}

export default function App() {
  return <ThemeProvider><RootProviders /></ThemeProvider>;
}
