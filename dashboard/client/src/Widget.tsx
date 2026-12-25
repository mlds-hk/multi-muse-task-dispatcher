// 桌面小工具：一句答「有冇 job 做緊」，BLOCKED 優先警示。
// 數據同 App 一樣經 getDashboard 即時讀中間層，連唔到就老實講。
// 語言跟 App 頁頂嘅中／英切換（localStorage 同一 key）。

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { initialLang } from "./lang";
import { widgetId } from "./spaceTarget";
import { Glance, useWidgetSize, WidgetFrame } from "./widget-kit";

// 任務標題好長，widget 行寬有限：按顯示闊度截短（中文字計 2 單位），
// 唔好俾 kit 嘅 ellipsis 截到溢出 widget 盒。
function truncateTitle(title: string, maxUnits: number): string {
  let units = 0;
  let out = "";
  for (const ch of title) {
    const w = /[^\x00-\xff]/.test(ch) ? 2 : 1;
    if (units + w > maxUnits) return `${out.trimEnd()}…`;
    units += w;
    out += ch;
  }
  return out;
}

const STR = {
  zh: {
    label: "中間層",
    jobsLabel: "中間層 job",
    loading: "載入中",
    offline: "連唔到",
    offlineLevel: "離線",
    offlineCaption: "撳入去睇錯誤原因",
    unit: "件",
    blockedLevel: "BLOCKED 等決定",
    runningLevel: "做緊",
    idleLevel: "冇 job 做緊",
    runningDetail: "做緊",
    caption: (running: number, waiting: number, done: number, showRunning: boolean) =>
      `${showRunning ? `做緊 ${running} · ` : ""}等接 ${waiting} · 已完成 ${done}`,
    hbIdle: (who: string) => ` · ${who} heartbeat 閒置`,
  },
  en: {
    label: "Middleware",
    jobsLabel: "Middleware jobs",
    loading: "Loading",
    offline: "Offline",
    offlineLevel: "Offline",
    offlineCaption: "Tap to see the error",
    unit: "tasks",
    blockedLevel: "BLOCKED — decision needed",
    runningLevel: "Running",
    idleLevel: "No jobs running",
    runningDetail: "Running",
    caption: (running: number, waiting: number, done: number, showRunning: boolean) =>
      `${showRunning ? `Running ${running} · ` : ""}Waiting ${waiting} · Done ${done}`,
    hbIdle: (who: string) => ` · ${who} heartbeat idle`,
  },
};

export function Widget() {
  const s = STR[initialLang()];
  const size = useWidgetSize();
  const dash = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.getDashboard({}),
    refetchInterval: 60_000,
  });
  const d = dash.data;

  let body;
  if (dash.isPending) {
    body = <Glance label={s.label} value="…" caption={s.loading} />;
  } else if (!d || !d.ok) {
    body = (
      <Glance
        label={s.label}
        value={s.offline}
        tone="alert"
        level={s.offlineLevel}
        caption={s.offlineCaption}
      />
    );
  } else {
    const running = d.counts["IN_PROGRESS"] ?? 0;
    const blocked = d.counts["BLOCKED"] ?? 0;
    const waiting =
      (d.counts["DELIVERED"] ?? 0) +
      (d.counts["ACK_PICKUP"] ?? 0) +
      (d.counts["WAITING"] ?? 0);
    const done = d.counts["DONE"] ?? 0;
    const hbStale = ["A", "B"].filter((w) => d.heartbeats[w]?.stale);
    const rows = d.tasks
      .filter((t) => t.status === "BLOCKED" || t.status === "IN_PROGRESS")
      .sort((a, b) => (b.updatedAt ?? "").localeCompare(a.updatedAt ?? ""))
      .slice(0, 4)
      .map((t) => ({
        id: t.id,
        title: `${t.owner} · ${truncateTitle(t.title, size === "large" ? 38 : 16)}`,
        detail: t.status === "BLOCKED" ? "BLOCKED" : s.runningDetail,
      }));
    body = (
      <Glance
        label={s.jobsLabel}
        value={blocked > 0 ? blocked : running}
        unit={s.unit}
        tone={blocked > 0 ? "alert" : hbStale.length ? "warn" : "ok"}
        level={
          blocked > 0 ? s.blockedLevel : running > 0 ? s.runningLevel : s.idleLevel
        }
        caption={
          s.caption(running, waiting, done, blocked > 0) +
          (blocked === 0 && running === 0 && hbStale.length
            ? s.hbIdle(hbStale.join("/"))
            : "")
        }
        rows={rows}
      />
    );
  }

  return (
    <WidgetFrame>
      <div data-widget={widgetId ?? "default"} style={{ display: "contents" }}>
        {body}
      </div>
    </WidgetFrame>
  );
}
