import { useState } from "react";
import { Avatar, Button, Dropdown, Modal, Space, Tag, Typography } from "antd";
import type { MenuProps } from "antd";
import { CrownOutlined, LoginOutlined, LogoutOutlined, SettingOutlined, TeamOutlined, UserOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context";
import { useAuthStore } from "../store";
import { ProfileModal } from "./ProfileModal";

const ROLE_COLOR: Record<string, string> = { admin: "gold", researcher: "blue", trader: "green" };

export function UserMenu() {
  const { user, isAuthenticated, logout } = useAuth();
  const hasPermission = useAuthStore((s) => s.hasPermission);
  const [profileOpen, setProfileOpen] = useState(false);
  const navigate = useNavigate();

  if (!isAuthenticated || !user) {
    return (
      <Button type="primary" ghost icon={<LoginOutlined />} onClick={() => navigate("/login")} size="middle">
        登录
      </Button>
    );
  }

  const handleLogoutConfirm = () => {
    Modal.confirm({
      title: "确认退出登录",
      content: "退出后需要重新输入账号密码登录系统，是否确定？",
      okText: "退出",
      okType: "danger",
      cancelText: "取消",
      onOk: async () => {
        await logout();
        navigate("/login");
      },
    });
  };

  const displayName = user.display_name || user.username;
  const menuItems: MenuProps["items"] = [
    {
      key: "user-info",
      disabled: true,
      label: (
        <div style={{ padding: "4px 0" }}>
          <Typography.Text strong>{displayName}</Typography.Text>
          <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>{user.email}</div>
          <div style={{ marginTop: 4, display: "flex", gap: 4, flexWrap: "wrap" }}>
            {user.is_superuser && <Tag color="volcano" icon={<CrownOutlined />}>Superuser</Tag>}
            {user.roles?.map((r) => <Tag color={ROLE_COLOR[r] ?? "default"} key={r}>{r}</Tag>)}
          </div>
        </div>
      ),
    },
    { key: "profile", icon: <SettingOutlined />, label: "账号设置", onClick: () => setProfileOpen(true) },
    { key: "workspace", icon: <UserOutlined />, label: "我的工作台", onClick: () => navigate("/me") },
    ...(hasPermission("users:manage")
      ? [{ key: "admin-users", icon: <TeamOutlined />, label: "用户管理", onClick: () => navigate("/admin/users") }]
      : []),
    { type: "divider" },
    { key: "logout", icon: <LogoutOutlined />, danger: true, label: "退出登录", onClick: handleLogoutConfirm },
  ];

  return (
    <>
      <Dropdown menu={{ items: menuItems }} placement="bottomRight" arrow>
        <Space style={{ cursor: "pointer", userSelect: "none" }}>
          <Avatar style={{ backgroundColor: user.is_superuser ? "var(--up)" : "var(--accent)" }} icon={<UserOutlined />} />
          <Typography.Text style={{ maxWidth: 120, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {displayName}
          </Typography.Text>
        </Space>
      </Dropdown>
      <ProfileModal open={profileOpen} onClose={() => setProfileOpen(false)} />
    </>
  );
}
