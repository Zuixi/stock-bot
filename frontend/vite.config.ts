import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

function getPackageName(id: string): string | null {
  const idx = id.lastIndexOf("node_modules/");
  if (idx === -1) return null;
  const rest = id.slice(idx + "node_modules/".length);
  if (rest.startsWith("@")) {
    const parts = rest.split("/");
    return parts.length >= 2 ? `${parts[0]}/${parts[1]}` : null;
  }
  return rest.split("/")[0] || null;
}

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          const pkg = getPackageName(id);
          if (!pkg) return undefined;
          if (
            pkg === "react" ||
            pkg === "react-dom" ||
            pkg === "react-router-dom" ||
            pkg === "react-router" ||
            pkg === "scheduler"
          ) {
            return "vendor-react";
          }
          if (
            pkg === "antd" ||
            pkg === "@ant-design/icons" ||
            pkg === "@ant-design/icons-svg" ||
            pkg.startsWith("rc-") ||
            pkg.startsWith("@rc-component/")
          ) {
            return "vendor-antd";
          }
          if (pkg === "@tanstack/react-query" || pkg === "zustand") {
            return "vendor-query";
          }
          return undefined;
        },
      },
    },
  },
  server: {
    host: "127.0.0.1", // Windows 下 vite 默认可能只绑 [::1]，Chromium/Playwright 走 IPv4 会拒连
    port: 3000,
    proxy: {
      // 统一经由 Gateway(:80) 反代——P7 端口收敛后 api/auth-service 无宿主机端口，
      // 直连 8000/8001 已不可达；走网关同时保住 Cookie 同源与 CSRF 链路
      "/api": {
        target: "http://localhost:80",
        changeOrigin: true,
      },
      "/auth": {
        target: "http://localhost:80",
        changeOrigin: true,
      },
      "/.well-known": {
        target: "http://localhost:80",
        changeOrigin: true,
      },
    },
  },
});
