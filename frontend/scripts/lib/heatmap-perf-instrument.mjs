// S1.5 热力图性能测量页面内探针（Playwright addInitScript）：longtask + ECharts.prototype.setOption 计时。
export const INSTRUMENT_SCRIPT = `(() => {
  window.__longTasks = [];
  window.__heatmapSetOptions = [];
  window.__protoState = "waiting";

  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) window.__longTasks.push({ d: e.duration, s: e.startTime });
    }).observe({ entryTypes: ["longtask"] });
  } catch {}

  const countLeaves = (data) =>
    Array.isArray(data) ? data.reduce((n, node) => n + (Array.isArray(node?.children) ? node.children.length : 1), 0) : 0;

  const patch = (ns) => {
    if (window.__protoState !== "waiting") return;
    try {
      if (!document.documentElement) { window.__protoState = "no-dom"; return; }
      const el = document.createElement("div");
      el.style.cssText = "width:40px;height:40px;position:absolute;left:-9999px;top:0";
      document.documentElement.appendChild(el);
      const proto = Object.getPrototypeOf(ns.init(el));
      const real = proto.setOption;
      proto.setOption = function (...args) {
        const leaves = ((args[0] && args[0].series) || []).reduce((n, s) => n + countLeaves(s && s.data), 0);
        const t0 = performance.now();
        const ret = real.apply(this, args);
        window.__heatmapSetOptions.push({ ms: Math.round(performance.now() - t0), leaves });
        return ret;
      };
      ns.dispose(el);
      el.remove();
      window.__protoState = "patched";
    } catch (e) {
      window.__protoState = "error: " + e;
    }
  };

  let stored;
  Object.defineProperty(window, "__heatmapEchartsNS", {
    configurable: true,
    get() { return stored; },
    set(v) { stored = v; patch(v); },
  });
})();`;

export async function resetObservations(page) {
  await page.evaluate(() => {
    window.__longTasks.length = 0;
    window.__heatmapSetOptions.length = 0;
    if (window.__heatmapPhases) window.__heatmapPhases.length = 0;
  });
}

export async function collectPageMetrics(page) {
  return page.evaluate(() => {
    const lt = (window.__longTasks || []).map((e) => Math.round(e.d));
    const so = window.__heatmapSetOptions || [];
    const ms = so.map((s) => s.ms);
    return {
      longTasks: lt,
      longest: lt.length ? Math.max(...lt) : 0,
      over50: lt.filter((d) => d > 50).length,
      over100: lt.filter((d) => d > 100).length,
      setOptionCount: so.length,
      setOptionMs: ms,
      setOptionLeaves: so.map((s) => s.leaves),
      setOptionTotalMs: ms.reduce((a, b) => a + b, 0),
      protoState: window.__protoState,
      phases: (window.__heatmapPhases || []).map((p) => ({ name: p.name, ms: Math.round(p.ms), leaves: p.leaves })),
    };
  });
}
