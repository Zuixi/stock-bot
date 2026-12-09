import { useEffect, useState } from "react";
import { Button, Divider, Form, Input, InputNumber, Modal, Popconfirm, Space, Switch, Table, message } from "antd";
import { fmtRiskPrice } from "@/shared/api/risk";
import { DeleteOutlined, ImportOutlined, PlusOutlined, SaveOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteRiskPosition,
  fetchRiskPortfolio,
  importRiskPositions,
  updateRiskPortfolio,
  upsertRiskPosition,
  type RiskPositionRecord,
} from "@/shared/api/risk";

interface PortfolioEditorModalProps {
  open: boolean;
  onClose: () => void;
}

export function PortfolioEditorModal({ open, onClose }: PortfolioEditorModalProps) {
  const queryClient = useQueryClient();
  const [metaForm] = Form.useForm();
  const [posForm] = Form.useForm();
  const [replaceOnImport, setReplaceOnImport] = useState(false);

  const portfolioQuery = useQuery({
    queryKey: ["risk-portfolio"],
    queryFn: fetchRiskPortfolio,
    enabled: open,
  });

  useEffect(() => {
    if (portfolioQuery.data) {
      metaForm.setFieldsValue({
        name: portfolioQuery.data.name,
        cash: portfolioQuery.data.cash,
        peak_nav: portfolioQuery.data.peak_nav,
      });
    }
  }, [portfolioQuery.data, metaForm]);

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["risk-portfolio"] });
    void queryClient.invalidateQueries({ queryKey: ["risk-dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["risk-stress-test"] });
  };

  const saveMetaMutation = useMutation({
    mutationFn: updateRiskPortfolio,
    onSuccess: () => {
      message.success("组合资金设置已保存");
      invalidateAll();
    },
    onError: (err: Error) => message.error(err.message || "保存失败"),
  });

  const upsertPosMutation = useMutation({
    mutationFn: upsertRiskPosition,
    onSuccess: () => {
      message.success("持仓已保存");
      posForm.resetFields();
      invalidateAll();
    },
    onError: (err: Error) => message.error(err.message || "添加持仓失败"),
  });

  const deletePosMutation = useMutation({
    mutationFn: deleteRiskPosition,
    onSuccess: () => {
      message.success("已移除持仓");
      invalidateAll();
    },
    onError: (err: Error) => message.error(err.message || "删除失败"),
  });

  const importWatchlistMutation = useMutation({
    mutationFn: () => importRiskPositions({ from_watchlist: true, replace: replaceOnImport }),
    onSuccess: (res) => {
      message.success(`已从自选股导入 ${res.positions.length} 条持仓`);
      invalidateAll();
    },
    onError: (err: Error) => message.error(err.message || "自选股导入失败"),
  });

  const positions = portfolioQuery.data?.positions ?? [];

  return (
    <Modal
      open={open}
      onCancel={onClose}
      title="组合与持仓风控台账配置"
      width={860}
      footer={[
        <Button key="close" onClick={onClose}>
          关闭
        </Button>,
      ]}
      destroyOnClose={false}
    >
      <Form
        form={metaForm}
        layout="inline"
        onFinish={(vals) =>
          saveMetaMutation.mutate({
            name: vals.name,
            cash: vals.cash ?? 0,
            peak_nav: vals.peak_nav ?? null,
          })
        }
        style={{ gap: "8px 12px", marginBottom: 12 }}
      >
        <Form.Item name="name" label="组合名称" rules={[{ required: true, message: "请输入组合名称" }]}>
          <Input placeholder="核心多头组合" style={{ width: 160 }} />
        </Form.Item>
        <Form.Item name="cash" label="可用现金(元)">
          <InputNumber min={0} step={10000} style={{ width: 150 }} />
        </Form.Item>
        <Form.Item name="peak_nav" label="历史峰值净值(元)">
          <InputNumber min={0} step={10000} placeholder="留空自动推算" style={{ width: 150 }} />
        </Form.Item>
        <Form.Item>
          <Button
            type="primary"
            htmlType="submit"
            icon={<SaveOutlined />}
            loading={saveMetaMutation.isPending}
          >
            保存资金参数
          </Button>
        </Form.Item>
      </Form>

      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 8,
          padding: "8px 12px",
          borderRadius: 8,
          background: "var(--bg-panel)",
          border: "1px solid var(--border)",
          marginBottom: 12,
        }}
      >
        <span style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
          快速同步：将当前登录用户的自选股按默认等权/参考价镜像导入持仓台账。
        </span>
        <Space>
          <span style={{ fontSize: 12, color: "var(--text-secondary)" }}>覆盖现有持仓</span>
          <Switch size="small" checked={replaceOnImport} onChange={setReplaceOnImport} />
          <Button
            size="small"
            icon={<ImportOutlined />}
            loading={importWatchlistMutation.isPending}
            onClick={() => importWatchlistMutation.mutate()}
          >
            一键从自选股导入
          </Button>
        </Space>
      </div>

      <Divider orientation="left" style={{ margin: "12px 0", fontSize: 13 }}>
        录入 / 更新个股持仓
      </Divider>

      <Form
        form={posForm}
        layout="inline"
        initialValues={{ fixed_stop_pct: 8, atr_multiplier: 2.0 }}
        onFinish={(vals) =>
          upsertPosMutation.mutate({
            symbol: String(vals.symbol).trim().toUpperCase(),
            shares: Number(vals.shares),
            cost_price: Number(vals.cost_price),
            fixed_stop_pct: vals.fixed_stop_pct,
            atr_multiplier: vals.atr_multiplier,
            custom_stop_price: vals.custom_stop_price ?? null,
          })
        }
        style={{ gap: "8px 10px", marginBottom: 14 }}
      >
        <Form.Item name="symbol" label="代码" rules={[{ required: true, message: "必填" }]}>
          <Input placeholder="600519.SH" style={{ width: 120 }} />
        </Form.Item>
        <Form.Item name="shares" label="股数" rules={[{ required: true, message: "必填" }]}>
          <InputNumber min={100} step={100} placeholder="1000" style={{ width: 105 }} />
        </Form.Item>
        <Form.Item name="cost_price" label="成本价" rules={[{ required: true, message: "必填" }]}>
          <InputNumber min={0.01} step={0.1} placeholder="15.50" style={{ width: 100 }} />
        </Form.Item>
        <Form.Item name="fixed_stop_pct" label="固定止损%">
          <InputNumber min={1} max={50} step={0.5} style={{ width: 82 }} />
        </Form.Item>
        <Form.Item name="atr_multiplier" label="ATR倍数">
          <InputNumber min={0.5} max={6} step={0.5} style={{ width: 82 }} />
        </Form.Item>
        <Form.Item name="custom_stop_price" label="人工止损价">
          <InputNumber min={0.01} step={0.1} placeholder="可选" style={{ width: 92 }} />
        </Form.Item>
        <Form.Item>
          <Button
            type="primary"
            htmlType="submit"
            icon={<PlusOutlined />}
            loading={upsertPosMutation.isPending}
          >
            添加/更新
          </Button>
        </Form.Item>
      </Form>

      <Table<RiskPositionRecord>
        size="small"
        rowKey="symbol"
        loading={portfolioQuery.isLoading}
        dataSource={positions}
        pagination={{ pageSize: 6, hideOnSinglePage: true }}
        columns={[
          {
            title: "标的",
            dataIndex: "symbol",
            render: (sym: string, r) => (
              <span>
                <strong className="num">{sym}</strong>{" "}
                {r.name && <span style={{ color: "var(--text-secondary)", fontSize: 12 }}>{r.name}</span>}
              </span>
            ),
          },
          { title: "股数", dataIndex: "shares", align: "right", className: "num" },
          {
            title: "成本价",
            dataIndex: "cost_price",
            align: "right",
            className: "num",
            render: (v: number) => fmtRiskPrice(v),
          },
          {
            title: "固定止损%",
            dataIndex: "fixed_stop_pct",
            align: "right",
            className: "num",
            render: (v: number) => `${v}%`,
          },
          {
            title: "ATR倍数",
            dataIndex: "atr_multiplier",
            align: "right",
            className: "num",
            render: (v: number) => `${v}×`,
          },
          {
            title: "人工止损",
            dataIndex: "custom_stop_price",
            align: "right",
            className: "num",
            render: (v: number | null) => fmtRiskPrice(v),
          },
          {
            title: "操作",
            width: 72,
            align: "center",
            render: (_, r) => (
              <Popconfirm
                title={`移除 ${r.symbol}？`}
                onConfirm={() => deletePosMutation.mutate(r.symbol)}
                okText="移除"
                cancelText="取消"
              >
                <Button type="text" size="small" danger icon={<DeleteOutlined />} aria-label={`移除 ${r.symbol}`} />
              </Popconfirm>
            ),
          },
        ]}
      />
    </Modal>
  );
}
