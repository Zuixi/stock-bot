import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { message } from "antd";
import { useAuth } from "@/features/auth";
import { addWatchlistItem, fetchWatchlists, removeWatchlistItem, type Watchlist } from "@/shared/api/watchlist";
import { useWatchlistStore } from "./store";

const mergeInFlight = new Map<string, Promise<void>>();
const EMPTY_WATCHLISTS: Watchlist[] = [];

export function useWatchlist() {
  const queryClient = useQueryClient();
  const { user, isAuthenticated, isAuthReady } = useAuth();
  const localStore = useWatchlistStore();
  const accountReady = isAuthReady && isAuthenticated && Boolean(user?.id);

  const { data: watchlistsData, isLoading, refetch } = useQuery<Watchlist[]>({
    queryKey: ["watchlists", user?.id],
    queryFn: fetchWatchlists,
    enabled: accountReady,
    staleTime: 30_000,
  });
  const watchlists = watchlistsData ?? EMPTY_WATCHLISTS;

  const serverSymbols = useMemo(() => {
    if (!accountReady || !watchlists.length) return [];
    const set = new Set<string>();
    watchlists.forEach((wl) => wl.items?.forEach((i) => set.add(i.symbol)));
    return Array.from(set);
  }, [accountReady, watchlists]);

  const [syncingSymbols, setSyncingSymbols] = useState<string[]>([]);

  useEffect(() => {
    if (!accountReady || !user?.id) {
      setSyncingSymbols((prev) => (prev.length === 0 ? prev : []));
      return;
    }
    const local = localStore.items;
    if (!local.length || mergeInFlight.has(user.id)) return;
    const toSync = local.filter((s) => !serverSymbols.includes(s));
    if (toSync.length < local.length) localStore.setItems(toSync);
    if (!toSync.length) return;

    setSyncingSymbols(toSync);
    const job = (async () => {
      const failed: string[] = [];
      for (const symbol of toSync) {
        try { await addWatchlistItem({ symbol }); } catch { failed.push(symbol); }
      }
      setSyncingSymbols([]);
      localStore.setItems(failed);
      const synced = toSync.length - failed.length;
      if (synced > 0) message.success(`已把 ${synced} 只本地自选同步到账户`);
      if (failed.length > 0) message.warning(`${failed.length} 只本地自选同步失败，稍后会重试`);
      await queryClient.invalidateQueries({ queryKey: ["watchlists", user.id] });
    })();
    mergeInFlight.set(user.id, job);
    void job.finally(() => mergeInFlight.delete(user.id));
  }, [accountReady, localStore, serverSymbols, queryClient, user?.id]);

  const items = accountReady ? Array.from(new Set([...serverSymbols, ...syncingSymbols])) : localStore.items;

  const invalidate = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["watchlists", user?.id] });
    queryClient.invalidateQueries({ queryKey: ["triage"] });
  }, [queryClient, user?.id]);

  const addMutation = useMutation({
    mutationFn: (symbol: string) => addWatchlistItem({ symbol }),
    onSuccess: (_, symbol) => { invalidate(); message.success(`已添加 ${symbol} 到自选`); },
    onError: (err: unknown) => message.error(err instanceof Error ? err.message : "添加自选失败"),
  });

  const removeMutation = useMutation({
    mutationFn: (symbol: string) => removeWatchlistItem(symbol),
    onSuccess: (_, symbol) => { invalidate(); message.success(`已从自选移除 ${symbol}`); },
    onError: (err: unknown) => message.error(err instanceof Error ? err.message : "移除自选失败"),
  });

  const requireReady = useCallback(() => {
    if (isAuthReady) return true;
    message.info("正在确认登录状态，请稍后再试");
    return false;
  }, [isAuthReady]);

  const toggle = useCallback((symbol: string) => {
    if (!requireReady()) return;
    if (!isAuthenticated) return localStore.toggle(symbol);
    (items.includes(symbol) ? removeMutation : addMutation).mutate(symbol);
  }, [requireReady, isAuthenticated, items, addMutation, removeMutation, localStore]);

  const remove = useCallback((symbol: string) => {
    if (!requireReady()) return;
    if (!isAuthenticated) return localStore.remove(symbol);
    removeMutation.mutate(symbol);
  }, [requireReady, isAuthenticated, removeMutation, localStore]);

  const clear = useCallback(async () => {
    if (!requireReady()) return;
    if (!isAuthenticated) return localStore.clear();
    for (const symbol of items) {
      try { await removeWatchlistItem(symbol); } catch { /* ignore */ }
    }
    invalidate();
    message.success("已清空自选股");
  }, [requireReady, isAuthenticated, items, invalidate, localStore]);

  return {
    items,
    watchlists,
    isLoading: accountReady ? isLoading : false,
    toggle,
    remove,
    clear,
    refetch,
    isMutating: addMutation.isPending || removeMutation.isPending,
  };
}
