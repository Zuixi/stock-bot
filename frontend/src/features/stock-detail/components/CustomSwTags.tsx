import { useMemo, useState } from "react";
import { Button, Modal, Select, Space, Spin, Tag, Typography, message } from "antd";
import { EditOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchStockSwTags, fetchSwOptions, updateStockSwTags } from "@/shared/api/swIndustry";
import type { Exchange } from "@/shared/types";

const TAG_COLORS: Record<number, string> = { 2: "blue", 3: "purple" };
const STALE_TIME = 5 * 60_000;
const filterByLabel = (input: string, option?: { label?: unknown }) =>
  String(option?.label ?? "").toLowerCase().includes(input.toLowerCase());

export function CustomSwTags({ exchange, symbol, variant = "full" }: { exchange: Exchange; symbol: string; variant?: "full" | "controls" }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [selectedCodes, setSelectedCodes] = useState<string[]>([]);

  const { data: tags = [], isLoading, isError } = useQuery({
    queryKey: ["stock-sw-tags", exchange, symbol],
    queryFn: () => fetchStockSwTags(exchange, symbol),
    staleTime: STALE_TIME,
  });
  const tagsReady = !isLoading && !isError;

  const { data: l2Options = [] } = useQuery({ queryKey: ["sw-options", 2], queryFn: () => fetchSwOptions(2), staleTime: STALE_TIME, enabled: open });
  const { data: l3Options = [] } = useQuery({ queryKey: ["sw-options", 3], queryFn: () => fetchSwOptions(3), staleTime: STALE_TIME, enabled: open });

  const mutation = useMutation({
    mutationFn: (codes: string[]) => updateStockSwTags(exchange, symbol, codes),
    onSuccess: async (newTags) => {
      queryClient.setQueryData(["stock-sw-tags", exchange, symbol], newTags);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["market", "sw-industry-tree"] }),
        queryClient.invalidateQueries({ queryKey: ["sw-level1-stocks"] }),
        queryClient.invalidateQueries({ queryKey: ["sw-level2-stocks"] }),
        queryClient.invalidateQueries({ queryKey: ["sw-level3-stocks"] }),
      ]);
      message.success("分类标签已更新");
      setOpen(false);
    },
    onError: () => message.error("更新失败，请重试"),
  });

  const l2Values = selectedCodes.filter((c) => l2Options.some((o) => o.code === c));
  const l2Set = useMemo(() => new Set(l2Values), [l2Values]);
  const filteredL3 = useMemo(() => l3Options.filter((o) => o.parentCode && l2Set.has(o.parentCode)), [l3Options, l2Set]);
  const filteredL3Set = useMemo(() => new Set(filteredL3.map((o) => o.code)), [filteredL3]);
  const l3Values = selectedCodes.filter((c) => filteredL3Set.has(c));

  const handleL2Change = (codes: string[]) => {
    const nextL2 = new Set(codes);
    const allowedL3 = new Set(l3Options.filter((o) => o.parentCode && nextL2.has(o.parentCode)).map((o) => o.code));
    setSelectedCodes([...codes, ...selectedCodes.filter((c) => allowedL3.has(c))]);
  };

  if (isLoading && variant === "full") return <Spin size="small" />;

  const editButton = (
    <Button
      type="link"
      size="small"
      icon={<EditOutlined />}
      disabled={!tagsReady}
      title={tagsReady ? undefined : "标签未就绪，稍后重试"}
      onClick={() => { if (!tagsReady) return; setSelectedCodes(tags.map((t) => t.industryCode)); setOpen(true); }}
    >
      编辑
    </Button>
  );

  return (
    <>
      {variant === "controls" ? editButton : (
        <Space size={4} wrap>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>自定义分类：</Typography.Text>
          {tags.length === 0 && <Typography.Text type="secondary" style={{ fontSize: 12 }}>暂无</Typography.Text>}
          {tags.map((t) => <Tag key={t.industryCode} color={TAG_COLORS[t.level] ?? "default"}>{t.industryName}</Tag>)}
          {editButton}
        </Space>
      )}
      <Modal title="编辑自定义申万分类" open={open} onOk={() => mutation.mutate(selectedCodes)} onCancel={() => setOpen(false)} confirmLoading={mutation.isPending} width={520} destroyOnClose>
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <div>
            <Typography.Text strong>申万二级行业</Typography.Text>
            <Select
              mode="multiple" allowClear showSearch placeholder="选择二级行业（可多选）" style={{ width: "100%", marginTop: 8 }}
              value={l2Values} onChange={handleL2Change} filterOption={filterByLabel}
              options={l2Options.map((o) => ({ label: o.name, value: o.code }))}
            />
          </div>
          <div>
            <Typography.Text strong>申万三级行业</Typography.Text>
            <Select
              mode="multiple" allowClear showSearch disabled={l2Values.length === 0} style={{ width: "100%", marginTop: 8 }}
              placeholder={l2Values.length === 0 ? "请先选择二级行业" : "选择三级行业（可多选）"}
              value={l3Values} onChange={(codes) => setSelectedCodes([...l2Values, ...codes])} filterOption={filterByLabel}
              options={filteredL3.map((o) => ({ label: o.name, value: o.code }))}
            />
          </div>
        </Space>
      </Modal>
    </>
  );
}
