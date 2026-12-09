import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, Button, Input, Modal, Popconfirm, Select, Skeleton, message } from "antd";
import { CopyOutlined, DeleteOutlined, PlayCircleOutlined, ReloadOutlined, SaveOutlined } from "@ant-design/icons";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/features/auth";
import { ApiError } from "@/shared/api/client";
import {
  createStrategy,
  deleteStrategy,
  evaluateStrategy,
  fetchStrategies,
  runStrategyBacktest,
  updateStrategy,
  type StrategyConfig,
  type StrategyHoldingSignal,
  type StrategyItem,
} from "@/shared/api/strategy";
import { addWatchlistItem } from "@/shared/api/watchlist";
import {
  invalidateStrategyRelated,
  invalidateWatchlistRelated,
  QUERY_KEYS,
} from "@/shared/api/queryKeys";
import { formatAsOfDate } from "@/shared/ui";
import { SignalEvidenceDrawer } from "./SignalEvidenceDrawer";
import { StrategyReportTab } from "./StrategyReportTab";
import { StrategyRulesTab } from "./StrategyRulesTab";
import { StrategySignalsTab } from "./StrategySignalsTab";
import "../strategy.css";

type ActiveTab = "rules" | "today" | "report";

const DEFAULT_STRATEGY_CONFIG: StrategyConfig = {
  universe: {
    exclude_st: true,
    exclude_new_days: 180,
    exclude_unlock_days: 30,
    exclude_regulatory: true,
    exclude_company_red_flags: true,
    exclude_bse: false,
    min_avg_amount_yi: 0.8,
    sw_l1_allow: [],
  },
  factors: {
    max_pe_ttm: 30,
    min_roe: 14,
    min_ocf_to_net_profit: 0.8,
    max_pb: null,
    min_dv_ratio: null,
    min_trend_r2: 0.35,
    require_ma_bullish: false,
    weight_quality: 0.35,
    weight_value: 0.3,
    weight_trend: 0.2,
    weight_liquidity: 0.15,
  },
  regime: {
    cold_max_pos: 0.35,
    warming_max_pos: 0.8,
    neutral_max_pos: 0.7,
    hot_max_pos: 0.6,
    cooling_max_pos: 0.45,
    stop_loss_pct: 10,
    max_single_weight: 0.12,
    max_industry_weight: 0.25,
    max_holdings: 12,
    weighting_mode: "confidence",
  },
};

function cloneConfig(config: StrategyConfig): StrategyConfig {
  return {
    universe: {
      ...config.universe,
      sw_l1_allow: [...config.universe.sw_l1_allow],
    },
    factors: { ...config.factors },
    regime: { ...config.regime },
  };
}

export function StrategyWorkbench() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { isAuthenticated } = useAuth();
  const [messageApi, contextHolder] = message.useMessage();
  const [modalApi, modalContextHolder] = Modal.useModal();

  const [activeTab, setActiveTab] = useState<ActiveTab>("rules");
  const [selectedId, setSelectedId] = useState<string>("");
  const [draftConfig, setDraftConfig] = useState<StrategyConfig>(DEFAULT_STRATEGY_CONFIG);
  const [savedConfig, setSavedConfig] = useState<StrategyConfig>(DEFAULT_STRATEGY_CONFIG);
  const [debouncedConfig, setDebouncedConfig] = useState<StrategyConfig>(DEFAULT_STRATEGY_CONFIG);

  const [drawerSignal, setDrawerSignal] = useState<StrategyHoldingSignal | null>(null);
  const [addedSymbols, setAddedSymbols] = useState<Set<string>>(() => new Set());
  const [addingSymbol, setAddingSymbol] = useState<string | null>(null);

  const [cloneModalOpen, setCloneModalOpen] = useState(false);
  const [cloneName, setCloneName] = useState("");
  const [cloneDesc, setCloneDesc] = useState("");

  const skipNextDebounceRef = useRef(false);
  const lastBacktestKeyRef = useRef<string | null>(null);

  const strategiesQuery = useQuery({
    queryKey: QUERY_KEYS.strategies,
    queryFn: fetchStrategies,
    staleTime: 60_000,
    retry: 1,
  });

  const strategies = strategiesQuery.data?.items ?? [];

  const selectedStrategy: StrategyItem | undefined = useMemo(
    () => strategies.find((item) => item.id === selectedId) ?? strategies[0],
    [strategies, selectedId]
  );

  // Sync initial or deleted selection cleanly
  useEffect(() => {
    if (!strategies.length) return;
    const exists = strategies.some((s) => s.id === selectedId);
    if (!selectedId || !exists) {
      const first = strategies[0];
      const nextCfg = cloneConfig(first.config);
      skipNextDebounceRef.current = true;
      setSelectedId(first.id);
      setDraftConfig(nextCfg);
      setSavedConfig(cloneConfig(nextCfg));
      setDebouncedConfig(cloneConfig(nextCfg));
    }
  }, [strategies, selectedId]);

  // Debounce live evaluation ~250ms when sliders/rules change
  useEffect(() => {
    if (skipNextDebounceRef.current) {
      skipNextDebounceRef.current = false;
      setDebouncedConfig(draftConfig);
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedConfig(draftConfig);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [draftConfig]);

  const evaluateQuery = useQuery({
    queryKey: [...QUERY_KEYS.strategyEvaluate, selectedStrategy?.id ?? "default", debouncedConfig],
    queryFn: () =>
      evaluateStrategy(debouncedConfig, {
        strategy_id: selectedStrategy?.is_template ? undefined : selectedStrategy?.id,
      }),
    enabled: strategies.length > 0 || strategiesQuery.isFetched,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
    retry: 1,
  });

  const {
    mutate: mutateBacktest,
    data: backtestData,
    isPending: backtestPending,
    isError: backtestIsError,
    error: backtestErrorObj,
  } = useMutation({
    mutationFn: (cfg: StrategyConfig) => runStrategyBacktest({ config: cfg }),
  });

  const triggerBacktest = useCallback(
    (cfg: StrategyConfig) => {
      lastBacktestKeyRef.current = JSON.stringify(cfg);
      mutateBacktest(cfg);
    },
    [mutateBacktest]
  );

  // Tab-activated backtest on first entry or config change
  useEffect(() => {
    if (activeTab !== "report") return;
    const key = JSON.stringify(draftConfig);
    if (lastBacktestKeyRef.current !== key && !backtestPending) {
      triggerBacktest(draftConfig);
    }
  }, [activeTab, draftConfig, backtestPending, triggerBacktest]);

  const promptLogin = useCallback(
    (reason: string) => {
      modalApi.confirm({
        title: "需要登录账户",
        content: reason,
        okText: "去登录",
        cancelText: "稍后再说",
        onOk: () => navigate("/login?returnTo=%2Fstrategy"),
      });
    },
    [modalApi, navigate]
  );

  const handleSelectStrategy = (id: string) => {
    const found = strategies.find((s) => s.id === id);
    if (!found) return;
    const nextCfg = cloneConfig(found.config);
    skipNextDebounceRef.current = true;
    setSelectedId(found.id);
    setDraftConfig(nextCfg);
    setSavedConfig(cloneConfig(nextCfg));
    setDebouncedConfig(cloneConfig(nextCfg));
    lastBacktestKeyRef.current = null;
  };

  const handleConfigChange = useCallback((next: StrategyConfig) => {
    setDraftConfig(next);
  }, []);

  const isDirty = useMemo(
    () => JSON.stringify(draftConfig) !== JSON.stringify(savedConfig),
    [draftConfig, savedConfig]
  );

  const createMutation = useMutation({
    mutationFn: () =>
      createStrategy({
        name: cloneName.trim(),
        description: cloneDesc.trim(),
        base_template_key: selectedStrategy?.base_template_key ?? "garp_quality",
        config: draftConfig,
      }),
    onSuccess: (created) => {
      setCloneModalOpen(false);
      skipNextDebounceRef.current = true;
      setSelectedId(created.id);
      setSavedConfig(cloneConfig(created.config));
      setDraftConfig(cloneConfig(created.config));
      void invalidateStrategyRelated(queryClient);
      messageApi.success(`已保存策略「${created.name}」`);
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 401) {
        setCloneModalOpen(false);
        promptLogin("登录后即可保存个人策略副本。");
        return;
      }
      messageApi.error(err instanceof Error ? err.message : "保存策略失败");
    },
  });

  const updateMutation = useMutation({
    mutationFn: () => {
      if (!selectedStrategy) throw new Error("未选择策略");
      return updateStrategy(selectedStrategy.id, { config: draftConfig });
    },
    onSuccess: (updated) => {
      setSavedConfig(cloneConfig(updated.config));
      void invalidateStrategyRelated(queryClient);
      messageApi.success("策略参数已保存");
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 401) {
        promptLogin("登录后即可更新个人策略参数。");
        return;
      }
      messageApi.error(err instanceof Error ? err.message : "更新策略失败");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteStrategy(id),
    onSuccess: () => {
      setSelectedId("");
      void invalidateStrategyRelated(queryClient);
      messageApi.success("已删除策略");
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 401) {
        promptLogin("登录后即可删除个人策略。");
        return;
      }
      messageApi.error(err instanceof Error ? err.message : "删除策略失败");
    },
  });

  const handleOpenClone = () => {
    if (!isAuthenticated) {
      promptLogin("登录后即可将当前策略配置另存为个人策略，模板浏览与回测无需登录。");
      return;
    }
    setCloneName(selectedStrategy ? `${selectedStrategy.name} · 副本` : "我的策略");
    setCloneDesc(selectedStrategy?.description ?? "");
    setCloneModalOpen(true);
  };

  const handleSaveCurrent = () => {
    if (!isAuthenticated) {
      promptLogin("登录后即可保存对个人策略的修改。");
      return;
    }
    updateMutation.mutate();
  };

  const handleRunBacktestHeader = () => {
    setActiveTab("report");
    triggerBacktest(draftConfig);
  };

  const handleAddWatchlist = useCallback(
    async (symbol: string) => {
      setAddingSymbol(symbol);
      try {
        await addWatchlistItem({ symbol });
        setAddedSymbols((prev) => {
          const next = new Set(prev);
          next.add(symbol);
          return next;
        });
        void invalidateWatchlistRelated(queryClient);
        messageApi.success(`已将 ${symbol} 加入自选`);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          promptLogin("登录后可将调仓标的加入自选股清单。");
          return;
        }
        messageApi.error(err instanceof Error ? err.message : "加入自选失败");
      } finally {
        setAddingSymbol(null);
      }
    },
    [messageApi, promptLogin, queryClient]
  );

  const selectOptions = useMemo(() => {
    const templates = strategies.filter((s) => s.is_template);
    const custom = strategies.filter((s) => !s.is_template);
    const groups: Array<{ label: string; options: Array<{ label: string; value: string }> }> = [];
    if (templates.length > 0) {
      groups.push({
        label: "精选模板",
        options: templates.map((s) => ({ label: s.name, value: s.id })),
      });
    }
    if (custom.length > 0) {
      groups.push({
        label: "我的策略",
        options: custom.map((s) => ({ label: s.name, value: s.id })),
      });
    }
    return groups;
  }, [strategies]);

  const evaluateData = evaluateQuery.data;
  const pitOk = evaluateData?.data_available ?? false;
  const pitLabel = evaluateData?.as_of
    ? `时点数据 · ${formatAsOfDate(evaluateData.as_of)}`
    : pitOk
      ? "时点数据就绪"
      : evaluateQuery.isLoading
        ? "加载时点数据…"
        : "时点数据待同步";

  const backtestErrorMsg = backtestIsError
    ? backtestErrorObj instanceof Error
      ? backtestErrorObj.message
      : "回测计算失败"
    : null;

  if (strategiesQuery.isLoading && strategies.length === 0) {
    return (
      <div className="strategy-page">
        <Skeleton active paragraph={{ rows: 8 }} />
      </div>
    );
  }

  if (strategiesQuery.isError && strategies.length === 0) {
    return (
      <div className="strategy-page">
        <Alert
          type="error"
          showIcon
          message="策略列表加载失败"
          description={
            strategiesQuery.error instanceof Error
              ? strategiesQuery.error.message
              : "无法获取策略配置，请检查网络或服务状态。"
          }
          action={
            <Button size="small" icon={<ReloadOutlined />} onClick={() => strategiesQuery.refetch()}>
              重试
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="strategy-page">
      {contextHolder}
      {modalContextHolder}

      {/* Minimal Top Header */}
      <header className="strategy-header">
        <div className="strategy-header__left">
          <Select
            className="strategy-header__select"
            data-testid="strategy-select"
            value={selectedStrategy?.id}
            options={selectOptions}
            onChange={handleSelectStrategy}
            placeholder="选择策略"
          />

          <span className="strategy-pit" title="Point-in-Time 无未来函数时点状态">
            <span className={`strategy-pit__dot ${pitOk ? "strategy-pit__dot--ok" : "strategy-pit__dot--warn"}`} />
            <span className="num">{pitLabel}</span>
          </span>

          {selectedStrategy?.description && (
            <span className="strategy-header__desc" title={selectedStrategy.description}>
              {selectedStrategy.description}
            </span>
          )}
        </div>

        <div className="strategy-header__actions">
          {selectedStrategy && !selectedStrategy.is_template && isDirty && (
            <Button
              icon={<SaveOutlined />}
              loading={updateMutation.isPending}
              onClick={handleSaveCurrent}
            >
              保存
            </Button>
          )}

          <Button icon={<CopyOutlined />} onClick={handleOpenClone}>
            另存副本
          </Button>

          {selectedStrategy && !selectedStrategy.is_template && isAuthenticated && (
            <Popconfirm
              title="删除该个人策略？"
              description="删除后无法恢复，内置模板不受影响。"
              okText="删除"
              cancelText="取消"
              onConfirm={() => deleteMutation.mutate(selectedStrategy.id)}
            >
              <Button icon={<DeleteOutlined />} loading={deleteMutation.isPending} />
            </Popconfirm>
          )}

          <Button
            type="primary"
            icon={<PlayCircleOutlined />}
            data-testid="strategy-run-backtest"
            loading={backtestPending}
            onClick={handleRunBacktestHeader}
          >
            运行回测
          </Button>
        </div>
      </header>

      {/* Clean 3-tab underline nav */}
      <nav className="strategy-tabs" role="tablist" aria-label="策略工作台视图">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "rules"}
          data-testid="strategy-tab-rules"
          className={`strategy-tab ${activeTab === "rules" ? "strategy-tab--active" : ""}`}
          onClick={() => setActiveTab("rules")}
        >
          策略规则
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "today"}
          data-testid="strategy-tab-today"
          className={`strategy-tab ${activeTab === "today" ? "strategy-tab--active" : ""}`}
          onClick={() => setActiveTab("today")}
        >
          今日调仓
          {evaluateData && (
            <span className="strategy-tab__count num">{evaluateData.signals.length}</span>
          )}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "report"}
          data-testid="strategy-tab-report"
          className={`strategy-tab ${activeTab === "report" ? "strategy-tab--active" : ""}`}
          onClick={() => setActiveTab("report")}
        >
          回测与风控
        </button>
      </nav>

      {/* Recoverable evaluate error / empty data notice */}
      {evaluateQuery.isError && (
        <div className="strategy-notice" role="alert">
          <span>
            {evaluateQuery.error instanceof Error
              ? `策略实时评估失败：${evaluateQuery.error.message}`
              : "策略实时评估失败，请重试。"}
          </span>
          <Button size="small" icon={<ReloadOutlined />} onClick={() => evaluateQuery.refetch()}>
            重试
          </Button>
        </div>
      )}

      {evaluateData && !evaluateData.data_available && (
        <div className="strategy-notice" role="status">
          <span>
            {evaluateData.missing_reason ||
              "当前点位行情或基本面快照尚未就绪，暂无法生成有效调仓信号。"}
          </span>
          <Button size="small" icon={<ReloadOutlined />} onClick={() => evaluateQuery.refetch()}>
            刷新状态
          </Button>
        </div>
      )}

      {/* Tab Content */}
      {activeTab === "rules" && (
        <StrategyRulesTab
          config={draftConfig}
          onChange={handleConfigChange}
          evaluateData={evaluateData}
          evaluateLoading={evaluateQuery.isFetching}
          onSelectSignal={setDrawerSignal}
        />
      )}

      {activeTab === "today" && (
        <StrategySignalsTab
          evaluateData={evaluateData}
          loading={evaluateQuery.isFetching}
          onSelectSignal={setDrawerSignal}
          onAddWatchlist={handleAddWatchlist}
          addedSymbols={addedSymbols}
          addingSymbol={addingSymbol}
        />
      )}

      {activeTab === "report" && (
        <StrategyReportTab
          config={draftConfig}
          onConfigChange={handleConfigChange}
          evaluateData={evaluateData}
          backtestData={backtestData}
          backtestLoading={backtestPending}
          backtestError={backtestErrorMsg}
          onRunBacktest={() => triggerBacktest(draftConfig)}
        />
      )}

      {/* Slide-over Evidence Drawer */}
      <SignalEvidenceDrawer
        signal={drawerSignal}
        open={Boolean(drawerSignal)}
        onClose={() => setDrawerSignal(null)}
        onAddWatchlist={handleAddWatchlist}
        addedSymbols={addedSymbols}
        addingSymbol={addingSymbol}
      />

      {/* Clone / Save As Modal */}
      <Modal
        title="另存为个人策略"
        open={cloneModalOpen}
        okText="保存副本"
        cancelText="取消"
        confirmLoading={createMutation.isPending}
        okButtonProps={{ disabled: !cloneName.trim() }}
        onOk={() => createMutation.mutate()}
        onCancel={() => setCloneModalOpen(false)}
      >
        <div style={{ display: "flex", flexDirection: "column", gap: 12, paddingTop: 8 }}>
          <div>
            <div className="strategy-section-label">策略名称</div>
            <Input
              maxLength={120}
              value={cloneName}
              onChange={(e) => setCloneName(e.target.value)}
              placeholder="输入策略名称"
            />
          </div>
          <div>
            <div className="strategy-section-label">策略说明（可选）</div>
            <Input.TextArea
              rows={3}
              maxLength={400}
              value={cloneDesc}
              onChange={(e) => setCloneDesc(e.target.value)}
              placeholder="记录核心思路与适用市场环境"
            />
          </div>
        </div>
      </Modal>
    </div>
  );
}
