import { useEffect, useMemo, useState } from "react";
import { Button, Descriptions, Drawer, Form, Input, Modal, Select, Space, Typography, message } from "antd";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { listRoles, provisionUser, reactivateUser, replaceRoles, resetPassword, suspendUser, type AdminUser, type ProvisionResult } from "@/shared/api/admin";
import { RoleTags, StatusTag } from "./StatusTag";

function useRoleOptions(enabled: boolean) {
  const { data } = useQuery({ queryKey: ["admin", "roles"], queryFn: () => listRoles(), enabled, staleTime: 5 * 60_000 });
  return useMemo(() => (data ?? []).map((r) => ({ value: r.id, label: `${r.name}（${r.id}）` })), [data]);
}

export function InitialPasswordModal({ result, onClose }: { result: ProvisionResult | null; onClose: () => void }) {
  if (!result) return null;
  return (
    <Modal title="初始密码（仅显示这一次）" open onCancel={onClose} footer={<Button type="primary" onClick={onClose}>我已转交，关闭</Button>} closable={false} maskClosable={false}>
      <Typography.Paragraph>账号 <Typography.Text strong>{result.user.username}</Typography.Text> 的初始密码：</Typography.Paragraph>
      <Typography.Paragraph copyable={{ text: result.initial_password }}>
        <code style={{ fontSize: 16, padding: "4px 8px", background: "var(--bg-panel)" }}>{result.initial_password}</code>
      </Typography.Paragraph>
      <Typography.Paragraph type="secondary">{new Date(result.expires_at).toLocaleString()} 前有效；首次登录时必须修改。</Typography.Paragraph>
    </Modal>
  );
}

export function ProvisionUserModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [form] = Form.useForm();
  const [passwordResult, setPasswordResult] = useState<ProvisionResult | null>(null);
  const queryClient = useQueryClient();
  const roleOptions = useRoleOptions(open);

  const { isPending, mutate } = useMutation({
    mutationFn: (p: { username: string; email: string; display_name?: string; roles: string[] }) => provisionUser(p),
    onSuccess: (r) => {
      message.success(`已为 ${r.user.username} 开户`);
      queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      setPasswordResult(r);
      form.resetFields();
    },
    onError: () => message.error("开户失败，请检查填写与角色"),
  });

  return (
    <>
      <Modal title="开户" open={open} onCancel={onClose} onOk={() => form.submit()} okText="开户并生成临时密码" confirmLoading={isPending} destroyOnClose>
        <Form form={form} layout="vertical" onFinish={(v) => mutate(v)} requiredMark="optional">
          <Form.Item name="username" label="用户名" rules={[{ required: true, message: "请输入用户名" }, { pattern: /^[a-zA-Z0-9_-]{3,64}$/, message: "3-64 位字母/数字/下划线/中划线" }]}><Input autoComplete="off" /></Form.Item>
          <Form.Item name="email" label="邮箱" rules={[{ required: true, message: "请输入邮箱" }, { type: "email", message: "邮箱格式不正确" }]}><Input autoComplete="off" /></Form.Item>
          <Form.Item name="display_name" label="显示名（可选）"><Input /></Form.Item>
          <Form.Item name="roles" label="角色（必选）" rules={[{ required: true, message: "开户必须指定至少一个角色" }]}>
            <Select mode="multiple" options={roleOptions} placeholder="选择该账号的角色" />
          </Form.Item>
        </Form>
      </Modal>
      <InitialPasswordModal result={passwordResult} onClose={() => setPasswordResult(null)} />
    </>
  );
}

export function RoleAssignModal({ user, onClose }: { user: AdminUser | null; onClose: () => void }) {
  const [roles, setRoles] = useState<string[]>([]);
  const queryClient = useQueryClient();
  const options = useRoleOptions(!!user);
  useEffect(() => { setRoles(user?.roles ?? []); }, [user]);

  const { isPending, mutate } = useMutation({
    mutationFn: () => replaceRoles(user!.id, roles),
    onSuccess: () => { message.success("角色已更新，该用户需重新登录"); queryClient.invalidateQueries({ queryKey: ["admin", "users"] }); onClose(); },
    onError: () => message.error("角色更新失败"),
  });

  if (!user) return null;
  return (
    <Modal title={`修改 ${user.username} 的角色`} open onCancel={onClose} onOk={() => mutate()} okText="保存角色" confirmLoading={isPending} okButtonProps={{ disabled: roles.length === 0 }}>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>替换式：未勾选的角色会被移除。保存后该用户的所有设备会退出登录。</Typography.Paragraph>
      <Select mode="multiple" style={{ width: "100%" }} value={roles} onChange={setRoles} options={options} placeholder="选择角色（至少一个）" />
    </Modal>
  );
}

export function UserDetailDrawer({ user, onClose }: { user: AdminUser | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const [passwordResult, setPasswordResult] = useState<ProvisionResult | null>(null);
  const [roleModalOpen, setRoleModalOpen] = useState(false);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["admin", "users"] });

  const suspend = useMutation({ mutationFn: () => suspendUser(user!.id), onSuccess: () => { message.success("已停用，其所有会话已退出"); invalidate(); }, onError: () => message.error("停用失败") });
  const reactivate = useMutation({ mutationFn: () => reactivateUser(user!.id), onSuccess: () => { message.success("已重新启用"); invalidate(); }, onError: () => message.error("启用失败") });
  const reset = useMutation({ mutationFn: () => resetPassword(user!.id), onSuccess: (r) => { invalidate(); setPasswordResult(r); }, onError: () => message.error("重置失败") });

  if (!user) return null;
  const confirmSuspend = () => Modal.confirm({
    title: `停用 ${user.username}？`, content: "停用后该用户立即无法登录，所有设备会退出。",
    okText: "停用", okType: "danger", cancelText: "取消", onOk: () => suspend.mutate(),
  });

  return (
    <>
      <Drawer title={user.username} open onClose={onClose} width={420}>
        <Descriptions column={1} size="small" bordered>
          <Descriptions.Item label="状态"><StatusTag user={user} /></Descriptions.Item>
          <Descriptions.Item label="显示名">{user.display_name || "—"}</Descriptions.Item>
          <Descriptions.Item label="邮箱">{user.email}</Descriptions.Item>
          <Descriptions.Item label="角色"><RoleTags roles={user.roles} /></Descriptions.Item>
          <Descriptions.Item label="最近登录">{user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "从未登录"}</Descriptions.Item>
          <Descriptions.Item label="创建时间">{new Date(user.created_at).toLocaleString()}</Descriptions.Item>
          {user.status_reason && <Descriptions.Item label="停用原因">{user.status_reason}</Descriptions.Item>}
        </Descriptions>
        <Space style={{ marginTop: 16, width: "100%", justifyContent: "flex-start" }}>
          {user.status === "active" && <a onClick={confirmSuspend} style={{ color: "var(--up)" }}>停用</a>}
          {user.status === "suspended" && <a onClick={() => reactivate.mutate()} style={{ color: "var(--down)" }}>重新启用</a>}
          <a onClick={() => setRoleModalOpen(true)}>改角色</a>
          <a onClick={() => reset.mutate()}>重置密码</a>
        </Space>
      </Drawer>
      <InitialPasswordModal result={passwordResult} onClose={() => setPasswordResult(null)} />
      {roleModalOpen && <RoleAssignModal user={user} onClose={() => setRoleModalOpen(false)} />}
    </>
  );
}
