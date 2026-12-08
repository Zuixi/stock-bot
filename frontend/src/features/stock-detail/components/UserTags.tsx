import { useState } from "react";
import { Button, Input, Space, Spin, Tag, Tooltip, Typography, message } from "antd";
import { LockOutlined, PlusOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { addStockUserTag, fetchStockUserTags, removeStockUserTag } from "@/shared/api/userTags";
import { useAuth } from "@/features/auth";
import type { Exchange } from "@/shared/types";

export function UserTags({ exchange, symbol }: { exchange: Exchange; symbol: string }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { user, isAuthenticated } = useAuth();
  const [inputVisible, setInputVisible] = useState(false);
  const [inputValue, setInputValue] = useState("");

  const { data: tags = [], isLoading } = useQuery({
    queryKey: ["stock-user-tags", user?.id, exchange, symbol],
    queryFn: () => fetchStockUserTags(exchange, symbol),
    enabled: Boolean(isAuthenticated && user?.id),
    staleTime: 5 * 60_000,
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["stock-user-tags", user?.id, exchange, symbol] });
    await queryClient.invalidateQueries({ queryKey: ["all-tags", user?.id] });
  };

  const addMutation = useMutation({
    mutationFn: (tagName: string) => addStockUserTag(exchange, symbol, tagName),
    onSuccess: async () => { await invalidate(); message.success("标签已添加"); setInputValue(""); setInputVisible(false); },
    onError: () => message.error("添加失败"),
  });
  const removeMutation = useMutation({
    mutationFn: (tagName: string) => removeStockUserTag(exchange, symbol, tagName),
    onSuccess: async () => { await invalidate(); message.success("标签已删除"); },
    onError: () => message.error("删除失败"),
  });

  const confirmInput = () => {
    const value = inputValue.trim();
    if (value && !tags.some((t) => t.tag_name === value)) addMutation.mutate(value);
    else { setInputVisible(false); setInputValue(""); }
  };

  if (!isAuthenticated) {
    return (
      <Space size={4} wrap>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>自定义标签：</Typography.Text>
        <Tooltip title="请登录后使用与管理个性化标签">
          <Button type="dashed" size="small" icon={<LockOutlined />} onClick={() => navigate("/login")}>登录后添加标签</Button>
        </Tooltip>
      </Space>
    );
  }
  if (isLoading) return <Spin size="small" />;

  return (
    <Space size={4} wrap>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>自定义标签：</Typography.Text>
      {!tags.length && !inputVisible && <Typography.Text type="secondary" style={{ fontSize: 12 }}>暂无</Typography.Text>}
      {tags.map((t) => (
        <Tag
          key={t.tag_name}
          color="green"
          closable
          onClose={(e) => { e.preventDefault(); removeMutation.mutate(t.tag_name); }}
          style={{ cursor: "pointer" }}
          onClick={() => navigate(`/tags/${encodeURIComponent(t.tag_name)}`)}
        >
          {t.tag_name}
        </Tag>
      ))}
      {inputVisible ? (
        <Input
          size="small" style={{ width: 100 }} value={inputValue}
          onChange={(e) => setInputValue(e.target.value)} onBlur={confirmInput} onPressEnter={confirmInput}
          autoFocus maxLength={64} placeholder="标签名"
        />
      ) : (
        <Button type="dashed" size="small" icon={<PlusOutlined />} onClick={() => setInputVisible(true)}>添加</Button>
      )}
    </Space>
  );
}
