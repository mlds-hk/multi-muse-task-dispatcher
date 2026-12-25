// 中間層 Dashboard — 除決定掣外只讀。你一眼睇到 Muse A/B 有冇 job 做緊、
// 邊件 BLOCKED 等佢拍板、任務依賴圖（邊件等邊件）、GPU lock、
// quota、heartbeat。
// 數據經 server action 即時 fetch 中間層（8790），前端唔掂私有 IP。
// 唯一寫入係 BLOCKED 任務嘅決定掣：記錄工作流程決定、解封任務；
// 佢唔係平台批准掣，代替唔到助理平台自己嘅批准卡。
// 中／英文切換：介面文字全雙語（任務標題、thread 內容係數據，唔譯），
// 選擇存 localStorage，預設中文。

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { SafeAreaTopScrim } from "@hatch/space-sdk/client";
import { api, type ApiResponse } from "./api";
import { buildDependencyLayers } from "./dependencyGraph";
import { initialLang, LANG_KEY, type Lang } from "./lang";

type Dashboard = ApiResponse<typeof api, "getDashboard">;
type Task = Dashboard["tasks"][number];
type TaskDetail = ApiResponse<typeof api, "getTask">;

const STALE_MIN = 20; // IN_PROGRESS 超 20 分鐘無更新 = 警告（協議規矩）
const DONE_SHOW = 10;

const STR = {
  zh: {
    eyebrow: "Muse A / B 中間層",
    loading: "載入中…",
    cantConnect: "連唔到中間層",
    jobsRunning: (n: number) => `有 ${n} 件 job 做緊`,
    noJobs: "而家冇 job 做緊",
    refresh: "重新整理",
    updating: "更新緊…",
    refreshAria: "重新整理",
    tzLabel: "香港",
    autoRefresh: "30 秒自動更新",
    noFakeData: "攞唔到真數據，下面唔會用假數據頂替。",
    attemptedAt: (t: string) => `嘗試時間 ${t}（香港）`,
    loadFailed: "載入失敗",
    statRunning: "做緊",
    statWaiting: "等接/等依賴",
    statBlocked: "BLOCKED",
    statDone: "已完成",
    blockedAlert: (n: number) =>
      `有 ${n} 件 BLOCKED 等你決定 — 展開下面卡片睇 decision_request 內容同要批範圍。`,
    heartbeat: "Heartbeat",
    normal: "正常",
    idle: "閒置",
    noRecord: "無記錄",
    gpuLock: "GPU lock",
    noData: "無資料",
    inUse: (lock: string) => `使用中：${lock}`,
    free: "空閒",
    weeklyQuota: "每週額度",
    notReported: "未報告",
    quotaAria: (who: string, pct: number | null) =>
      `Muse ${who} 每週額度用咗 ${pct == null ? "未知" : `${pct}%`}`,
    extraRemaining: (v: string) => `額外剩 ${v}`,
    resets: (v: string) => `重置 ${v}`,
    reported: (age: string) => `${age}報告`,
    filterAria: "按負責人篩選",
    filterAll: "全部",
    filterLabel: (label: string) => `篩選 ${label}`,
    sectionBlocked: "BLOCKED · 等你決定",
    sectionRunning: "做緊",
    sectionWaiting: "等候中",
    sectionOther: "其他狀態",
    sectionDeps: "依賴圖",
    depsCaption: "↓ 表示下面要等上面完成；同一行可以平行做。",
    waitingFor: (titles: string) => `等緊：${titles}`,
    dependsOn: (titles: string) => `依賴：${titles}`,
    taskCount: (n: number) => `${n} 件`,
    emptyAll: "而家冇進行中、等候或者 BLOCKED 嘅任務。",
    emptyOwner: (owner: string) =>
      `Muse ${owner} 而家冇進行中、等候或者 BLOCKED 嘅任務。`,
    doneSection: "已完成",
    latest: (shown: number, total: number) => `最近 ${shown} / ${total} 件`,
    noDone: "未有完成記錄。",
    showAllDone: (n: number) => `顯示全部 ${n} 件已完成`,
    showAllDoneAria: "顯示全部已完成",
    collapse: "收起",
    collapseDoneAria: "收起已完成列表",
    status: {
      BLOCKED: "BLOCKED · 等決定",
      IN_PROGRESS: "做緊",
      ACK_PICKUP: "已接、未開工",
      DELIVERED: "等接",
      WAITING: "等依賴",
      DONE: "已完成",
      UNKNOWN: "未載入",
    } as Record<string, string>,
    ownerAria: (owner: string) => `負責 Muse ${owner}`,
    dispatched: (by: string, owner: string) => `${by} 派俾 ${owner}`,
    blockedReason: (r: string) => `卡住原因：${r}`,
    staleWarn: (mins: number, limit: number) =>
      `⚠ 已 ${mins} 分鐘無更新（超過 ${limit} 分鐘，可能卡住）`,
    lastActivity: (t: string) => `最後活動 ${t}`,
    started: (t: string) => `開工 ${t}`,
    completedAt: (t: string) => `完成 ${t}`,
    qaRounds: (n: number) => `問答 ${n} 輪`,
    showThread: "睇 thread / 詳情",
    hideThread: "收起 thread",
    expandThreadAria: (id: string) => `展開 ${id} thread`,
    collapseThreadAria: (id: string) => `收起 ${id} thread`,
    threadLoading: "載入 thread…",
    threadLoadFailed: (e: string) => `載入失敗：${e}`,
    goal: "目標",
    boundaries: "界線",
    deliverables: "交付",
    criteria: "完成準則",
    result: "結果",
    threadCount: (n: number) => `Thread（${n} 條）`,
    noMessages: "（無訊息）",
    decisionRequest: "decision_request · 要你決定",
    decideTitle: "需要你拍板",
    decideHint:
      "揀一個，決定會記錄入任務 thread 並解封任務。呢度只記錄工作流程決定，唔代替平台批准卡。",
    decideConfirm: (choice: string) => `確認決定：「${choice}」？`,
    decideSubmit: "確認記錄",
    decideCancel: "取消",
    decideSubmitting: "記錄緊…",
    decideDone: (choice: string) => `已記錄決定：「${choice}」，任務已解封。`,
    decideFailed: (e: string) => `決定未記錄：${e}`,
    langToggleAria: "切換語言",
  },
  en: {
    eyebrow: "Muse A / B Middleware",
    loading: "Loading…",
    cantConnect: "Can't reach the middleware",
    jobsRunning: (n: number) => (n === 1 ? "1 job running" : `${n} jobs running`),
    noJobs: "No jobs running",
    refresh: "Refresh",
    updating: "Updating…",
    refreshAria: "Refresh",
    tzLabel: "HKT",
    autoRefresh: "auto-refresh every 30s",
    noFakeData: "Couldn't fetch live data — no placeholder data shown below.",
    attemptedAt: (t: string) => `Attempted ${t} (HKT)`,
    loadFailed: "Load failed",
    statRunning: "Running",
    statWaiting: "Waiting",
    statBlocked: "BLOCKED",
    statDone: "Done",
    blockedAlert: (n: number) =>
      n === 1
        ? "1 task is BLOCKED awaiting your decision — expand the card below to see the decision_request and approval scope."
        : `${n} tasks are BLOCKED awaiting your decision — expand the cards below to see the decision_request and approval scope.`,
    heartbeat: "Heartbeat",
    normal: "Normal",
    idle: "Idle",
    noRecord: "No record",
    gpuLock: "GPU lock",
    noData: "No data",
    inUse: (lock: string) => `In use: ${lock}`,
    free: "Free",
    weeklyQuota: "Weekly quota",
    notReported: "Not reported",
    quotaAria: (who: string, pct: number | null) =>
      `Muse ${who} weekly quota ${pct == null ? "unknown" : `${pct}% used`}`,
    extraRemaining: (v: string) => `Extra left ${v}`,
    resets: (v: string) => `resets ${v}`,
    reported: (age: string) => `reported ${age}`,
    filterAria: "Filter by owner",
    filterAll: "All",
    filterLabel: (label: string) => `Filter: ${label}`,
    sectionBlocked: "BLOCKED · Awaiting your decision",
    sectionRunning: "Running",
    sectionWaiting: "Waiting",
    sectionOther: "Other statuses",
    sectionDeps: "Dependency graph",
    depsCaption:
      "↓ means the row below waits for the row above; tasks in the same row can run in parallel.",
    waitingFor: (titles: string) => `Waiting on: ${titles}`,
    dependsOn: (titles: string) => `Depends on: ${titles}`,
    taskCount: (n: number) => (n === 1 ? "1 task" : `${n} tasks`),
    emptyAll: "No running, waiting, or BLOCKED tasks right now.",
    emptyOwner: (owner: string) =>
      `Muse ${owner} has no running, waiting, or BLOCKED tasks right now.`,
    doneSection: "Done",
    latest: (shown: number, total: number) => `latest ${shown} / ${total}`,
    noDone: "No completed tasks yet.",
    showAllDone: (n: number) => `Show all ${n} completed tasks`,
    showAllDoneAria: "Show all completed tasks",
    collapse: "Collapse",
    collapseDoneAria: "Collapse completed list",
    status: {
      BLOCKED: "BLOCKED · decision needed",
      IN_PROGRESS: "Running",
      ACK_PICKUP: "Picked up",
      DELIVERED: "Waiting to be picked up",
      WAITING: "Waiting on dependencies",
      DONE: "Done",
      UNKNOWN: "Not loaded",
    } as Record<string, string>,
    ownerAria: (owner: string) => `Owner: Muse ${owner}`,
    dispatched: (by: string, owner: string) => `assigned by ${by} to ${owner}`,
    blockedReason: (r: string) => `Blocked: ${r}`,
    staleWarn: (mins: number, limit: number) =>
      `⚠ No update for ${mins} min (over ${limit} min — may be stuck)`,
    lastActivity: (t: string) => `Last activity ${t}`,
    started: (t: string) => `started ${t}`,
    completedAt: (t: string) => `done ${t}`,
    qaRounds: (n: number) => (n === 1 ? "1 Q&A round" : `${n} Q&A rounds`),
    showThread: "View thread / details",
    hideThread: "Hide thread",
    expandThreadAria: (id: string) => `Expand thread for ${id}`,
    collapseThreadAria: (id: string) => `Collapse thread for ${id}`,
    threadLoading: "Loading thread…",
    threadLoadFailed: (e: string) => `Load failed: ${e}`,
    goal: "Goal",
    boundaries: "Boundaries",
    deliverables: "Deliverables",
    criteria: "Done criteria",
    result: "Result",
    threadCount: (n: number) => (n === 1 ? "Thread (1 message)" : `Thread (${n} messages)`),
    noMessages: "(no messages)",
    decisionRequest: "decision_request · needs your decision",
    decideTitle: "Your call",
    decideHint:
      "Pick one — the decision is recorded in the task thread and unblocks the task. This records a workflow decision only; it does not replace platform approval cards.",
    decideConfirm: (choice: string) => `Confirm decision: "${choice}"?`,
    decideSubmit: "Record decision",
    decideCancel: "Cancel",
    decideSubmitting: "Recording…",
    decideDone: (choice: string) =>
      `Decision recorded: "${choice}" — task unblocked.`,
    decideFailed: (e: string) => `Decision not recorded: ${e}`,
    langToggleAria: "Switch language",
  },
};

type Strings = (typeof STR)["zh"];

function fmtHkt(iso: string | null, lang: Lang): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat(lang === "en" ? "en-US" : "zh-HK", {
    timeZone: "Asia/Hong_Kong",
    month: lang === "en" ? "short" : "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(d);
}

function ageText(iso: string | null, now: number, lang: Lang): string {
  if (!iso) return "";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return "";
  const mins = Math.round((now - t) / 60000);
  if (lang === "en") {
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins} min ago`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours}h ${mins % 60}m ago`;
    const days = Math.floor(hours / 24);
    return days === 1 ? "1 day ago" : `${days} days ago`;
  }
  if (mins < 1) return "啱啱";
  if (mins < 60) return `${mins} 分鐘前`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} 小時 ${mins % 60} 分前`;
  return `${Math.floor(hours / 24)} 日前`;
}

function ageSecsText(secs: number | null, lang: Lang): string {
  if (secs == null) return STR[lang].notReported;
  if (lang === "en") {
    if (secs < 90) return `${Math.round(secs)}s ago`;
    if (secs < 5400) return `${Math.round(secs / 60)} min ago`;
    return `${(secs / 3600).toFixed(1)}h ago`;
  }
  if (secs < 90) return `${Math.round(secs)} 秒前`;
  if (secs < 5400) return `${Math.round(secs / 60)} 分鐘前`;
  return `${(secs / 3600).toFixed(1)} 小時前`;
}

function fmtReset(v: string | null): string {
  if (!v) return "";
  const m = v.match(/^\d{4}-(\d{2})-(\d{2})\s+(\d{2}:\d{2})/);
  return m ? `${m[1]}/${m[2]} ${m[3]}` : v;
}

// 額外額度數據係「40億」呢類中文單位；英文版換算做 B（40億 = 4B）。
function extraValue(v: string, lang: Lang): string {
  if (lang !== "en") return v;
  const m = v.match(/^([\d.]+)\s*億$/);
  if (!m) return v;
  const billions = Number(m[1]) / 10;
  return `${Number.isInteger(billions) ? billions : billions.toFixed(1)}B`;
}

// server action 嘅錯誤訊息係中文；英文版喺前端對應翻譯已知訊息。
function translateError(msg: string, lang: Lang): string {
  if (lang === "zh") return msg;
  if (msg.includes("連唔到中間層")) {
    return "Can't reach the middleware. Your server may be off, the bridge service stopped, or the private-network tunnel down. Tap Refresh to retry.";
  }
  const http = msg.match(/HTTP (\d+)，(.+?)）/);
  if (http) return `Middleware returned an error (HTTP ${http[1]}, ${http[2]})`;
  if (msg.includes("數據格式")) return "Middleware returned data in an unexpected format.";
  if (msg.includes("任務詳情")) return "Couldn't fetch task details (unknown error).";
  if (msg.includes("中間層數據")) return "Couldn't fetch middleware data (unknown error).";
  return msg;
}

const MSG_TYPE_EN: Record<string, string> = {
  info: "Info",
  question: "Question",
  answer: "Answer",
  milestone: "Milestone",
  update: "Update",
  ack: "Acknowledged",
  pickup: "Picked up",
  blocked: "Blocked",
  done: "Done",
  result: "Result",
};

function ownerColor(owner: string): string {
  return owner === "B" ? "var(--agent-b)" : "var(--agent-a)";
}

function OwnerBadge({ owner, lang }: { owner: string; lang: Lang }) {
  return (
    <span
      className="mono inline-flex h-5 min-w-5 items-center justify-center rounded px-1 text-[11px] font-bold text-white"
      style={{ backgroundColor: ownerColor(owner) }}
      aria-label={STR[lang].ownerAria(owner)}
    >
      {owner}
    </span>
  );
}

function StatusPill({ status, lang }: { status: string; lang: Lang }) {
  const color =
    status === "BLOCKED"
      ? "var(--bad)"
      : status === "IN_PROGRESS"
        ? "var(--ok)"
        : status === "WAITING"
          ? "var(--dep)"
          : status === "DONE" || status === "UNKNOWN"
            ? "var(--dim)"
            : "var(--warn)";
  return (
    <span
      className="inline-flex max-w-[46%] shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-center text-xs font-semibold leading-tight"
      style={{
        color,
        border: `1px ${status === "WAITING" ? "dashed" : "solid"} ${color}`,
      }}
    >
      <span
        className={`h-1.5 w-1.5 shrink-0 rounded-full ${status === "IN_PROGRESS" ? "pulse-dot" : ""}`}
        style={{ backgroundColor: color }}
      />
      {STR[lang].status[status] ?? status}
    </span>
  );
}

function DependencyGraph({ tasks, lang }: { tasks: Task[]; lang: Lang }) {
  const s: Strings = STR[lang];
  const layers = useMemo(() => buildDependencyLayers(tasks), [tasks]);
  if (layers.length === 0) return null;
  const nodeById = new Map(layers.flat().map((n) => [n.id, n]));
  const nodeCount = layers.reduce((sum, layer) => sum + layer.length, 0);
  const titleOf = (id: string) => nodeById.get(id)?.title ?? id;

  return (
    <section aria-label={s.sectionDeps} className="mt-4">
      <h2 className="text-lg font-bold">
        {s.sectionDeps}
        <span className="mono ml-2 text-sm text-[var(--dim)]">
          {s.taskCount(nodeCount)}
        </span>
      </h2>
      <p className="mt-0.5 text-sm text-[var(--dim)]">{s.depsCaption}</p>
      <div
        className="mt-2.5 rounded-[var(--radius)] bg-[var(--surface)] p-3"
        style={{ border: "1px solid var(--border)" }}
      >
        {layers.map((layer, layerIndex) => (
          <div key={layerIndex}>
            {layerIndex > 0 && (
              <div
                aria-hidden="true"
                className="py-1 text-center text-lg leading-none text-[var(--dim)]"
              >
                ↓
              </div>
            )}
            <div className="flex flex-wrap justify-center gap-2">
              {layer.map((node) => {
                const waitingTitles =
                  node.waitingOn.length > 0
                    ? node.waitingOn.map((w) => w.title)
                    : node.dependsOn.map(titleOf);
                return (
                  <article
                    key={node.id}
                    className="min-w-0 max-w-[320px] flex-[1_1_150px] rounded-lg bg-[var(--surface-2)] p-3"
                    style={{
                      border:
                        node.status === "WAITING"
                          ? "1px dashed var(--dep)"
                          : node.status === "BLOCKED"
                            ? "1px solid var(--bad)"
                            : "1px solid var(--border)",
                    }}
                  >
                    <div className="flex items-start gap-2">
                      {node.owner && <OwnerBadge owner={node.owner} lang={lang} />}
                      <h3 className="min-w-0 flex-1 break-words text-sm font-semibold leading-snug">
                        {node.title}
                      </h3>
                    </div>
                    <p className="mono mt-1 break-words text-[11px] text-[var(--dim)]">
                      {node.id}
                    </p>
                    <div className="mt-2">
                      <StatusPill status={node.status} lang={lang} />
                    </div>
                    {node.status === "WAITING" && waitingTitles.length > 0 ? (
                      <p
                        className="mt-2 break-words text-sm font-medium"
                        style={{ color: "var(--dep)" }}
                      >
                        {s.waitingFor(waitingTitles.join(lang === "zh" ? "、" : ", "))}
                      </p>
                    ) : node.dependsOn.length > 0 ? (
                      <p className="mt-2 break-words text-xs text-[var(--dim)]">
                        {s.dependsOn(
                          node.dependsOn
                            .map(titleOf)
                            .join(lang === "zh" ? "、" : ", "),
                        )}
                      </p>
                    ) : null}
                  </article>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function ThreadView({ taskId, lang }: { taskId: string; lang: Lang }) {
  const s: Strings = STR[lang];
  const detail = useQuery({
    queryKey: ["task", taskId],
    queryFn: () => api.getTask({ id: taskId }),
  });
  if (detail.isPending) {
    return <p className="py-3 text-sm text-[var(--dim)]">{s.threadLoading}</p>;
  }
  if (detail.error) {
    return (
      <p className="py-3 text-sm" style={{ color: "var(--bad)" }}>
        {s.threadLoadFailed(translateError(String(detail.error), lang))}
      </p>
    );
  }
  const d: TaskDetail = detail.data;
  if (!d.ok) {
    return (
      <p className="py-3 text-sm" style={{ color: "var(--bad)" }}>
        {translateError(d.error ?? "", lang)}
      </p>
    );
  }
  const t = d.task;
  return (
    <div className="space-y-3 pt-3">
      {t && (
        <dl className="space-y-2 text-sm">
          {t.goal && (
            <div>
              <dt className="font-semibold text-[var(--dim)]">{s.goal}</dt>
              <dd className="whitespace-pre-wrap break-words">{t.goal}</dd>
            </div>
          )}
          {t.boundaries && (
            <div>
              <dt className="font-semibold text-[var(--dim)]">{s.boundaries}</dt>
              <dd className="whitespace-pre-wrap break-words">{t.boundaries}</dd>
            </div>
          )}
          {t.deliverables && (
            <div>
              <dt className="font-semibold text-[var(--dim)]">{s.deliverables}</dt>
              <dd className="whitespace-pre-wrap break-words">{t.deliverables}</dd>
            </div>
          )}
          {t.criteria && (
            <div>
              <dt className="font-semibold text-[var(--dim)]">{s.criteria}</dt>
              <dd className="whitespace-pre-wrap break-words">{t.criteria}</dd>
            </div>
          )}
          {t.result && (
            <div>
              <dt className="font-semibold text-[var(--dim)]">{s.result}</dt>
              <dd className="whitespace-pre-wrap break-words">{t.result}</dd>
            </div>
          )}
        </dl>
      )}
      <div>
        <p className="pb-1 text-sm font-semibold text-[var(--dim)]">
          {s.threadCount(d.messages.length)}
        </p>
        {d.messages.length === 0 ? (
          <p className="text-sm text-[var(--dim)]">{s.noMessages}</p>
        ) : (
          <ol className="space-y-2">
            {d.messages.map((m) => {
              const isDecision = m.type === "decision_request";
              return (
                <li
                  key={m.seq}
                  className="rounded-lg bg-[var(--surface-2)] p-3"
                  style={
                    isDecision
                      ? { border: "1px solid var(--bad)" }
                      : undefined
                  }
                >
                  <p className="mono flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--dim)]">
                    <span>#{m.seq}</span>
                    <OwnerBadge owner={m.sender} lang={lang} />
                    <span
                      className="font-semibold"
                      style={isDecision ? { color: "var(--bad)" } : undefined}
                    >
                      {isDecision
                        ? s.decisionRequest
                        : lang === "en"
                          ? (MSG_TYPE_EN[m.type] ?? m.type)
                          : m.type}
                    </span>
                    <span>{fmtHkt(m.createdAt, lang)}</span>
                  </p>
                  <p className="mt-1.5 whitespace-pre-wrap break-words text-sm">
                    {m.body}
                  </p>
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </div>
  );
}

function DecisionButtons({ task, lang }: { task: Task; lang: Lang }) {
  const s: Strings = STR[lang];
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<string | null>(null);
  const [doneChoice, setDoneChoice] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: (choice: string) =>
      api.submitDecision({ id: task.id, choice }),
    onSuccess: (res) => {
      if (res.ok) {
        setDoneChoice(res.choice);
        setPending(null);
        void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
        void queryClient.invalidateQueries({ queryKey: ["task", task.id] });
      }
    },
  });
  if (doneChoice) {
    return (
      <p
        className="mt-2.5 rounded-lg p-2.5 text-sm font-medium"
        style={{ color: "var(--ok)", border: "1px solid var(--ok)" }}
        role="status"
      >
        {s.decideDone(doneChoice)}
      </p>
    );
  }
  const failed =
    mutation.data && !mutation.data.ok
      ? mutation.data.error
      : mutation.isError
        ? String(mutation.error)
        : null;
  return (
    <div
      className="mt-2.5 rounded-lg p-3"
      style={{ border: "1px solid var(--bad)" }}
    >
      <p className="text-sm font-semibold" style={{ color: "var(--bad)" }}>
        {s.decideTitle}
      </p>
      <p className="mt-1 text-xs leading-snug text-[var(--dim)]">
        {s.decideHint}
      </p>
      {pending ? (
        <div className="mt-2.5">
          <p className="text-sm font-medium">{s.decideConfirm(pending)}</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={mutation.isPending}
              onClick={() => mutation.mutate(pending)}
              className="inline-flex min-h-9 items-center rounded-lg px-3.5 text-sm font-semibold"
              style={{
                backgroundColor: "var(--accent)",
                color: "var(--on-accent)",
              }}
            >
              {mutation.isPending ? s.decideSubmitting : s.decideSubmit}
            </button>
            <button
              type="button"
              disabled={mutation.isPending}
              onClick={() => setPending(null)}
              className="inline-flex min-h-9 items-center rounded-lg bg-[var(--surface-2)] px-3.5 text-sm font-semibold text-[var(--text)]"
            >
              {s.decideCancel}
            </button>
          </div>
        </div>
      ) : (
        <div className="mt-2.5 flex flex-wrap gap-2">
          {task.decisionOptions.map((choice) => (
            <button
              key={choice}
              type="button"
              onClick={() => setPending(choice)}
              className="inline-flex min-h-9 items-center rounded-lg bg-[var(--surface-2)] px-3.5 text-sm font-semibold text-[var(--text)]"
            >
              {choice}
            </button>
          ))}
        </div>
      )}
      {failed && (
        <p className="mt-2 text-sm font-medium" style={{ color: "var(--bad)" }} role="alert">
          {s.decideFailed(failed)}
        </p>
      )}
    </div>
  );
}

function TaskCard({ task, now, lang }: { task: Task; now: number; lang: Lang }) {
  const s: Strings = STR[lang];
  const [open, setOpen] = useState(task.status === "BLOCKED");
  const staleMins =
    task.status === "IN_PROGRESS" && task.updatedAt
      ? Math.round((now - Date.parse(task.updatedAt)) / 60000)
      : null;
  const stale = staleMins != null && staleMins > STALE_MIN;
  return (
    <article
      className="rounded-[var(--radius)] bg-[var(--surface)] p-3.5"
      style={
        task.status === "BLOCKED"
          ? { border: "1px solid var(--bad)" }
          : { border: "1px solid var(--border)" }
      }
    >
      <div className="flex items-start gap-2.5">
        <OwnerBadge owner={task.owner} lang={lang} />
        <div className="min-w-0 flex-1">
          <h3 className="break-words text-base font-semibold leading-snug">
            {task.title}
          </h3>
          <p className="mono mt-0.5 break-words text-xs text-[var(--dim)]">
            {task.id}
            {task.createdBy ? ` · ${s.dispatched(task.createdBy, task.owner)}` : ""}
          </p>
        </div>
        <StatusPill status={task.status} lang={lang} />
      </div>

      {task.blockedReason && (
        <p
          className="mt-2.5 rounded-lg p-2.5 text-sm font-medium"
          style={{ color: "var(--bad)", border: "1px solid var(--bad)" }}
        >
          {s.blockedReason(task.blockedReason)}
        </p>
      )}
      {task.status === "BLOCKED" && task.decisionOptions.length > 0 && (
        <DecisionButtons task={task} lang={lang} />
      )}
      {task.status === "WAITING" &&
        (task.waitingOn.length > 0 || task.dependsOn.length > 0) && (
          <p
            className="mt-2.5 break-words rounded-lg p-2.5 text-sm font-medium"
            style={{ color: "var(--dep)", border: "1px dashed var(--dep)" }}
          >
            {s.waitingFor(
              (task.waitingOn.length > 0
                ? task.waitingOn.map((w) => w.title)
                : task.dependsOn
              ).join(lang === "zh" ? "、" : ", "),
            )}
          </p>
        )}
      {stale && staleMins != null && (
        <p
          className="mt-2.5 rounded-lg p-2.5 text-sm font-medium"
          style={{ color: "var(--warn)", border: "1px solid var(--warn)" }}
        >
          {s.staleWarn(staleMins, STALE_MIN)}
        </p>
      )}

      <p className="mono mt-2.5 text-xs text-[var(--dim)]">
        {s.lastActivity(fmtHkt(task.updatedAt, lang))}
        {task.updatedAt
          ? lang === "zh"
            ? `（${ageText(task.updatedAt, now, lang)}）`
            : ` (${ageText(task.updatedAt, now, lang)})`
          : ""}
        {task.startedAt ? ` · ${s.started(fmtHkt(task.startedAt, lang))}` : ""}
        {task.doneAt ? ` · ${s.completedAt(fmtHkt(task.doneAt, lang))}` : ""}
        {task.qaRounds > 0 ? ` · ${s.qaRounds(task.qaRounds)}` : ""}
      </p>

      <button
        type="button"
        aria-expanded={open}
        aria-label={open ? s.collapseThreadAria(task.id) : s.expandThreadAria(task.id)}
        onClick={() => setOpen((v) => !v)}
        className="mt-2 inline-flex min-h-9 items-center rounded-lg bg-[var(--surface-2)] px-3.5 text-sm font-semibold text-[var(--text)]"
      >
        {open ? s.hideThread : s.showThread}
      </button>
      {open && <ThreadView taskId={task.id} lang={lang} />}
    </article>
  );
}

function QuotaBar({
  who,
  data,
  lang,
}: {
  who: string;
  data: Dashboard["quota"][string] | undefined;
  lang: Lang;
}) {
  const s: Strings = STR[lang];
  const pct = data?.weeklyUsedPercent ?? null;
  const barColor =
    pct == null ? "var(--dim)" : pct >= 90 ? "var(--bad)" : pct >= 70 ? "var(--warn)" : "var(--ok)";
  return (
    <div>
      <div className="flex items-center gap-2">
        <OwnerBadge owner={who} lang={lang} />
        <span className="whitespace-nowrap text-sm font-semibold">{s.weeklyQuota}</span>
        <div
          className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-[var(--surface-2)]"
          role="img"
          aria-label={s.quotaAria(who, pct)}
        >
          <div
            className="h-full rounded-full"
            style={{ width: `${Math.min(100, Math.max(0, pct ?? 0))}%`, backgroundColor: barColor }}
          />
        </div>
        <span className="mono w-11 shrink-0 text-right text-base font-bold">
          {pct == null ? s.notReported : `${pct}%`}
        </span>
      </div>
      {data && (
        <p className="mono mt-0.5 text-xs leading-snug text-[var(--dim)]">
          {s.extraRemaining(extraValue(data.extraRemaining ?? "—", lang))}
          {data.resetAt ? ` · ${s.resets(fmtReset(data.resetAt))}` : ""} ·{" "}
          {s.reported(ageSecsText(data.ageSecs, lang))}
        </p>
      )}
    </div>
  );
}

function LangToggle({ lang, setLang }: { lang: Lang; setLang: (l: Lang) => void }) {
  return (
    <div
      className="flex shrink-0 overflow-hidden rounded-lg"
      style={{ border: "1px solid var(--border)" }}
      role="group"
      aria-label={STR[lang].langToggleAria}
    >
      {(
        [
          ["zh", "中文"],
          ["en", "EN"],
        ] as const
      ).map(([value, label]) => (
        <button
          key={value}
          type="button"
          aria-pressed={lang === value}
          aria-label={value === "zh" ? "中文版" : "English version"}
          onClick={() => setLang(value)}
          className="min-h-8 px-3 text-xs font-bold"
          style={
            lang === value
              ? { backgroundColor: "var(--accent)", color: "var(--on-accent)" }
              : { backgroundColor: "var(--surface)", color: "var(--dim)" }
          }
        >
          {label}
        </button>
      ))}
    </div>
  );
}

export function App() {
  const [lang, setLang] = useState<Lang>(initialLang);
  const s: Strings = STR[lang];
  useEffect(() => {
    try {
      window.localStorage.setItem(LANG_KEY, lang);
    } catch {
      // 存唔到都照切換，唔好阻住畫面。
    }
    document.documentElement.lang = lang === "en" ? "en" : "zh-HK";
  }, [lang]);

  const [ownerFilter, setOwnerFilter] = useState<"ALL" | "A" | "B">("ALL");
  const [showAllDone, setShowAllDone] = useState(false);
  const dash = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.getDashboard({}),
    refetchInterval: 30_000,
  });
  const now = Date.now();
  const d = dash.data;

  const groups = useMemo(() => {
    const tasks = (d?.tasks ?? []).filter(
      (t) => ownerFilter === "ALL" || t.owner === ownerFilter,
    );
    const byStatus = (statuses: string[]) =>
      tasks
        .filter((t) => statuses.includes(t.status))
        .sort((a, b) => (b.updatedAt ?? "").localeCompare(a.updatedAt ?? ""));
    const known = [
      "BLOCKED",
      "IN_PROGRESS",
      "ACK_PICKUP",
      "DELIVERED",
      "WAITING",
      "DONE",
    ];
    return {
      blocked: byStatus(["BLOCKED"]),
      running: byStatus(["IN_PROGRESS"]),
      waiting: byStatus(["DELIVERED", "ACK_PICKUP", "WAITING"]),
      done: byStatus(["DONE"]),
      other: tasks.filter((t) => !known.includes(t.status)),
    };
  }, [d, ownerFilter]);

  const runningCount = d?.counts["IN_PROGRESS"] ?? groups.running.length;
  const blockedCount = d?.counts["BLOCKED"] ?? groups.blocked.length;
  const waitingCount =
    (d?.counts["DELIVERED"] ?? 0) +
    (d?.counts["ACK_PICKUP"] ?? 0) +
    (d?.counts["WAITING"] ?? 0);
  const doneCount = d?.counts["DONE"] ?? groups.done.length;

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <SafeAreaTopScrim backgroundColor="var(--bg)" />
      <main className="mx-auto w-full max-w-3xl px-4 pb-10">
        {/* 頂部狀態帶：一眼答「有冇 job 做緊」 */}
        <section aria-label={lang === "en" ? "Live status" : "即時狀態"} className="pt-3">
          <div className="flex items-center justify-between gap-3">
            <p className="min-w-0 text-xs font-semibold text-[var(--dim)]">{s.eyebrow}</p>
            <LangToggle lang={lang} setLang={setLang} />
          </div>
          <div className="mt-1 flex items-start justify-between gap-3">
            <div className="min-w-0">
              {dash.isPending ? (
                <h1 className="text-2xl font-bold leading-tight">{s.loading}</h1>
              ) : d && !d.ok ? (
                <h1
                  className="text-2xl font-bold leading-tight"
                  style={{ color: "var(--bad)" }}
                >
                  {s.cantConnect}
                </h1>
              ) : runningCount > 0 ? (
                <h1 className="text-2xl font-bold leading-tight">
                  {lang === "zh" ? (
                    <>
                      有 <span className="mono">{runningCount}</span> 件 job 做緊
                    </>
                  ) : (
                    s.jobsRunning(runningCount)
                  )}
                </h1>
              ) : (
                <h1 className="text-2xl font-bold leading-tight">{s.noJobs}</h1>
              )}
            </div>
            <button
              type="button"
              aria-label={s.refreshAria}
              onClick={() => dash.refetch()}
              disabled={dash.isFetching}
              className="min-h-9 shrink-0 rounded-lg bg-[var(--accent)] px-3 text-sm font-bold text-[var(--on-accent)] disabled:opacity-50"
            >
              {dash.isFetching ? s.updating : s.refresh}
            </button>
          </div>
          {d?.ok && (
            <p className="mono mt-1 text-xs leading-snug text-[var(--dim)]">
              {fmtHkt(d.fetchedAt, lang)}
              {lang === "zh" ? `（${s.tzLabel}）` : ` (${s.tzLabel})`} · bridge v
              {d.version ?? "?"}
              {d.health ? ` · health ${d.health}` : ""} · {s.autoRefresh}
            </p>
          )}

          {d && !d.ok && (
            <div
              role="alert"
              className="mt-4 rounded-[var(--radius)] bg-[var(--surface)] p-4"
              style={{ border: "1px solid var(--bad)" }}
            >
              <p className="font-semibold" style={{ color: "var(--bad)" }}>
                {s.noFakeData}
              </p>
              <p className="mt-1 text-sm">{translateError(d.error ?? "", lang)}</p>
              <p className="mono mt-2 text-xs text-[var(--dim)]">
                {s.attemptedAt(fmtHkt(d.fetchedAt, lang))}
              </p>
            </div>
          )}
          {dash.error && (
            <div
              role="alert"
              className="mt-4 rounded-[var(--radius)] bg-[var(--surface)] p-4"
              style={{ border: "1px solid var(--bad)" }}
            >
              <p className="font-semibold" style={{ color: "var(--bad)" }}>
                {s.loadFailed}
              </p>
              <p className="mt-1 break-words text-sm">
                {translateError(String(dash.error), lang)}
              </p>
            </div>
          )}

          {d?.ok && (
            <>
              <div className="mt-3 grid grid-cols-4 gap-2">
                {[
                  { label: s.statRunning, value: runningCount, color: "var(--ok)" },
                  { label: s.statWaiting, value: waitingCount, color: "var(--warn)" },
                  { label: s.statBlocked, value: blockedCount, color: "var(--bad)" },
                  { label: s.statDone, value: doneCount, color: "var(--dim)" },
                ].map((stat) => (
                  <div
                    key={stat.label}
                    className="rounded-[var(--radius)] bg-[var(--surface)] px-2.5 py-2"
                    style={{ border: "1px solid var(--border)" }}
                  >
                    <p className="mono text-2xl font-bold leading-none" style={{ color: stat.color }}>
                      {stat.value}
                    </p>
                    <p className="mt-1 whitespace-nowrap text-[11px] font-semibold leading-none text-[var(--dim)]">
                      {stat.label}
                    </p>
                  </div>
                ))}
              </div>

              {blockedCount > 0 && (
                <p
                  role="alert"
                  className="mt-2.5 rounded-[var(--radius)] p-3 text-sm font-bold"
                  style={{ color: "var(--bad)", border: "1px solid var(--bad)" }}
                >
                  {s.blockedAlert(blockedCount)}
                </p>
              )}

              <div
                className="mt-2.5 space-y-2 rounded-[var(--radius)] bg-[var(--surface)] px-3 py-2.5"
                style={{ border: "1px solid var(--border)" }}
              >
                {/* Heartbeat：標題自己一行，A/B 徽章左邊對齊成一列 */}
                <div>
                  <h2 className="text-xs font-bold text-[var(--dim)]">{s.heartbeat}</h2>
                  <div className="mt-1 space-y-1">
                    {["A", "B"].map((who) => {
                      const hb = d.heartbeats[who];
                      return (
                        <div key={who} className="flex items-center gap-2 text-sm">
                          <OwnerBadge owner={who} lang={lang} />
                          {hb ? (
                            <>
                              <span
                                className={`h-2 w-2 shrink-0 rounded-full ${hb.stale ? "" : "pulse-dot"}`}
                                style={{
                                  backgroundColor: hb.stale ? "var(--warn)" : "var(--ok)",
                                }}
                              />
                              <span className="mono whitespace-nowrap">
                                {ageSecsText(hb.ageSecs, lang)}
                                {" · "}
                                {hb.stale ? (
                                  <span style={{ color: "var(--warn)" }}>{s.idle}</span>
                                ) : (
                                  <span style={{ color: "var(--ok)" }}>{s.normal}</span>
                                )}
                              </span>
                            </>
                          ) : (
                            <span className="text-[var(--dim)]">{s.noRecord}</span>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
                <div className="mono flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                  <h2 className="font-sans text-xs font-bold text-[var(--dim)]">{s.gpuLock}</h2>
                  {Object.keys(d.gpu).length === 0 && (
                    <span className="text-[var(--dim)]">{s.noData}</span>
                  )}
                  {Object.entries(d.gpu).map(([name, lock]) => (
                    <span key={name} className="flex flex-wrap gap-x-1.5">
                      <span className="font-bold">{name}</span>
                      {lock ? (
                        <span style={{ color: "var(--warn)" }}>{s.inUse(lock)}</span>
                      ) : (
                        <span style={{ color: "var(--ok)" }}>{s.free}</span>
                      )}
                    </span>
                  ))}
                </div>
                <div
                  className="space-y-2 pt-2"
                  style={{ borderTop: "1px solid var(--border)" }}
                >
                  <QuotaBar who="A" data={d.quota["A"]} lang={lang} />
                  <QuotaBar who="B" data={d.quota["B"]} lang={lang} />
                </div>
              </div>
            </>
          )}
        </section>

        {d?.ok && (
          <>
            <DependencyGraph tasks={d.tasks} lang={lang} />
            <div
              className="mt-4 flex gap-2"
              role="group"
              aria-label={s.filterAria}
            >
              {(
                [
                  ["ALL", s.filterAll],
                  ["A", "Muse A"],
                  ["B", "Muse B"],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={ownerFilter === value}
                  aria-label={s.filterLabel(label)}
                  onClick={() => setOwnerFilter(value)}
                  className="min-h-9 flex-1 rounded-lg px-3 text-sm font-bold sm:flex-none sm:px-5"
                  style={
                    ownerFilter === value
                      ? {
                          backgroundColor: "var(--accent)",
                          color: "var(--on-accent)",
                        }
                      : {
                          backgroundColor: "var(--surface)",
                          color: "var(--dim)",
                          border: "1px solid var(--border)",
                        }
                  }
                >
                  {label}
                </button>
              ))}
            </div>

            {(
              [
                [s.sectionBlocked, groups.blocked],
                [s.sectionRunning, groups.running],
                [s.sectionWaiting, groups.waiting],
                [s.sectionOther, groups.other],
              ] as const
            ).map(([title, tasks]) =>
              tasks.length ? (
                <section key={title} aria-label={title} className="mt-4">
                  <h2 className="text-lg font-bold">
                    {title}
                    <span className="mono ml-2 text-sm text-[var(--dim)]">
                      {s.taskCount(tasks.length)}
                    </span>
                  </h2>
                  <div className="mt-2.5 space-y-2.5">
                    {tasks.map((t) => (
                      <TaskCard key={t.id} task={t} now={now} lang={lang} />
                    ))}
                  </div>
                </section>
              ) : null,
            )}

            {groups.blocked.length === 0 &&
              groups.running.length === 0 &&
              groups.waiting.length === 0 && (
                <p className="mt-4 rounded-[var(--radius)] bg-[var(--surface)] p-3.5 text-sm text-[var(--dim)]" style={{ border: "1px solid var(--border)" }}>
                  {ownerFilter === "ALL" ? s.emptyAll : s.emptyOwner(ownerFilter)}
                </p>
              )}

            <section aria-label={s.doneSection} className="mt-4">
              <h2 className="text-lg font-bold">
                {s.doneSection}
                <span className="mono ml-2 text-sm text-[var(--dim)]">
                  {s.latest(
                    Math.min(groups.done.length, showAllDone ? groups.done.length : DONE_SHOW),
                    groups.done.length,
                  )}
                </span>
              </h2>
              {groups.done.length === 0 ? (
                <p className="mt-2.5 text-sm text-[var(--dim)]">{s.noDone}</p>
              ) : (
                <>
                  <div className="mt-2.5 space-y-2.5">
                    {(showAllDone ? groups.done : groups.done.slice(0, DONE_SHOW)).map(
                      (t) => (
                        <TaskCard key={t.id} task={t} now={now} lang={lang} />
                      ),
                    )}
                  </div>
                  {groups.done.length > DONE_SHOW && (
                    <button
                      type="button"
                      aria-label={showAllDone ? s.collapseDoneAria : s.showAllDoneAria}
                      onClick={() => setShowAllDone((v) => !v)}
                      className="mt-3 min-h-11 w-full rounded-lg bg-[var(--surface)] px-4 text-sm font-bold"
                      style={{ border: "1px solid var(--border)" }}
                    >
                      {showAllDone ? s.collapse : s.showAllDone(groups.done.length)}
                    </button>
                  )}
                </>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
