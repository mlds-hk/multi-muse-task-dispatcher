// 中間層 Dashboard — 只讀檢視 Muse A / Muse B 之間嘅 agent-bridge。
//
// 中間層（selfhost/ 嗰個 middleware）行喺你自己部伺服器上，建議只經
// 私有網絡（例如 Tailscale）存取，無 token、靠 source-IP allowlist 分 A/B。
// 前端唔可以直接 fetch 私有 IP（mixed content + CORS + 私有網絡限制），
// 所以全部經呢度嘅 server action 代 fetch：Bun fetch 經 egress tunnel
// proxy（port 3130）係 runtime 去私有網絡嘅路。連唔到就誠實回
// ok:false + 錯誤原因，前端明確顯示，唔用假數據、唔扮即時。
//
// 除決定掣外只讀：唯一寫入 action 係 submitDecision，記錄 owner 喺
// Dashboard 揀嘅工作流程決定、解封 BLOCKED 任務。佢唔係平台批准掣，
// 代替唔到助理平台自己嘅批准卡。

import { defineAction, z, type ActionsModule } from "@hatch/space-sdk";

// 【安裝時改呢度】改成你自己中間層嘅地址（私有網絡 IP 或 hostname + port）。
// 例： "http://my-server:8790"（用你私有網絡入面嘅 hostname 或 IP）。
const MIDDLEWARE_BASE_URL = "http://YOUR-SERVER-IP:8790";
const EGRESS_PROXY = "http://hatch-egress-proxy:3130";
const TIMEOUT_MS = 15_000;

class BridgeError extends Error {}

async function bridgePost(path: string, body: unknown): Promise<unknown> {
  let res: Response;
  try {
    res = await fetch(MIDDLEWARE_BASE_URL + path, {
      method: "POST",
      signal: AbortSignal.timeout(TIMEOUT_MS),
      headers: { accept: "application/json", "content-type": "application/json" },
      body: JSON.stringify(body),
      proxy: EGRESS_PROXY,
    } as RequestInit & { proxy: string });
  } catch {
    throw new BridgeError(
      "連唔到中間層，決定未記錄。可能係你部伺服器冇開或者私有網絡 tunnel 唔通，撳重新整理再試。",
    );
  }
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const msg = asString(asRecord(data).error);
    throw new BridgeError(
      msg || `中間層拒絕咗個決定（HTTP ${res.status}）`,
    );
  }
  return data;
}

async function bridgeJson(path: string): Promise<unknown> {
  let res: Response;
  try {
    res = await fetch(MIDDLEWARE_BASE_URL + path, {
      signal: AbortSignal.timeout(TIMEOUT_MS),
      headers: { accept: "application/json" },
      // Bun-only option: route through the egress tunnel proxy, the only
      // path from this runtime to the Tailscale address.
      proxy: EGRESS_PROXY,
    } as RequestInit & { proxy: string });
  } catch {
    throw new BridgeError(
      "連唔到中間層。可能係你部伺服器冇開、bridge 服務停咗，或者私有網絡 tunnel 唔通。撳重新整理再試。",
    );
  }
  if (!res.ok) {
    throw new BridgeError(`中間層回應錯誤（HTTP ${res.status}，${path}）`);
  }
  return res.json().catch(() => {
    throw new BridgeError("中間層回傳嘅數據格式唔啱");
  });
}

// ---- 回傳形狀（前端合約） ----

const heartbeatSchema = z.object({
  lastAt: z.string().nullable(),
  ageSecs: z.number().nullable(),
  stale: z.boolean(),
});

const quotaSchema = z.object({
  weeklyUsedPercent: z.number().nullable(),
  extraUsedPercent: z.number().nullable(),
  extraRemaining: z.string().nullable(),
  resetAt: z.string().nullable(),
  reportedAt: z.string().nullable(),
  ageSecs: z.number().nullable(),
});

const waitingOnSchema = z.object({
  id: z.string(),
  title: z.string(),
  status: z.string(),
});

const taskSchema = z.object({
  id: z.string(),
  title: z.string(),
  owner: z.string(),
  createdBy: z.string(),
  status: z.string(),
  dependsOn: z.array(z.string()),
  waitingOn: z.array(waitingOnSchema),
  decisionOptions: z.array(z.string()),
  blockedReason: z.string(),
  goal: z.string(),
  boundaries: z.string(),
  deliverables: z.string(),
  criteria: z.string(),
  result: z.string(),
  qaRounds: z.number(),
  createdAt: z.string().nullable(),
  updatedAt: z.string().nullable(),
  pickupAt: z.string().nullable(),
  startedAt: z.string().nullable(),
  doneAt: z.string().nullable(),
});

type Task = z.infer<typeof taskSchema>;

const messageSchema = z.object({
  seq: z.number(),
  sender: z.string(),
  type: z.string(),
  body: z.string(),
  createdAt: z.string().nullable(),
});

const dashboardResponse = z.object({
  ok: z.boolean(),
  error: z.string().nullable(),
  fetchedAt: z.string(),
  version: z.string().nullable(),
  health: z.string().nullable(),
  counts: z.record(z.string(), z.number()),
  heartbeats: z.record(z.string(), heartbeatSchema),
  gpu: z.record(z.string(), z.string().nullable()),
  quota: z.record(z.string(), quotaSchema),
  tasks: z.array(taskSchema),
  blockedEscalations: z.array(taskSchema),
});

const decisionResponse = z.object({
  ok: z.boolean(),
  error: z.string().nullable(),
  taskId: z.string(),
  choice: z.string(),
  taskStatus: z.string().nullable(),
});

const taskResponse = z.object({
  ok: z.boolean(),
  error: z.string().nullable(),
  fetchedAt: z.string(),
  task: taskSchema.nullable(),
  messages: z.array(messageSchema),
});

// ---- 防禦式解析：中間層欄位缺失/型別唔同都唔好成版爆 ----

function asRecord(v: unknown): Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v)
    ? (v as Record<string, unknown>)
    : {};
}

function asString(v: unknown): string {
  return typeof v === "string" ? v : v == null ? "" : String(v);
}

function asNullableString(v: unknown): string | null {
  return typeof v === "string" && v !== "" ? v : null;
}

function asNumber(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

// v0.5.0 依賴欄位：depends_on 係上游 id 清單，waiting_on 係未完成上游
// 嘅 {id,title,status}。舊後端冇呢啲欄位，缺失一律回空陣列，唔好爆。
function parseDependsOn(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const ids = raw.flatMap((v) => {
    if (typeof v === "string" && v !== "") return [v];
    const id = asString(asRecord(v).id);
    return id ? [id] : [];
  });
  return [...new Set(ids)];
}

function parseWaitingOn(raw: unknown): z.infer<typeof waitingOnSchema>[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  return raw.flatMap((v) => {
    if (typeof v === "string" && v !== "") {
      if (seen.has(v)) return [];
      seen.add(v);
      return [{ id: v, title: v, status: "UNKNOWN" }];
    }
    const o = asRecord(v);
    const id = asString(o.id);
    if (!id || seen.has(id)) return [];
    seen.add(id);
    return [
      {
        id,
        title: asString(o.title) || id,
        status: asString(o.status) || "UNKNOWN",
      },
    ];
  });
}

function parseTask(raw: unknown): Task | null {
  const t = asRecord(raw);
  const id = asString(t.id);
  if (!id) return null;
  return {
    id,
    title: asString(t.title) || id,
    owner: asString(t.owner) || "?",
    createdBy: asString(t.created_by),
    status: asString(t.status) || "UNKNOWN",
    dependsOn: parseDependsOn(t.depends_on),
    waitingOn: parseWaitingOn(t.waiting_on),
    decisionOptions: Array.isArray(t.decision_options)
      ? t.decision_options.filter(
          (v): v is string => typeof v === "string" && v !== "",
        )
      : [],
    blockedReason: asString(t.blocked_reason),
    goal: asString(t.goal),
    boundaries: asString(t.boundaries),
    deliverables: asString(t.deliverables),
    criteria: asString(t.criteria),
    result: asString(t.result),
    qaRounds: asNumber(t.qa_rounds) ?? 0,
    createdAt: asNullableString(t.created_at),
    updatedAt: asNullableString(t.updated_at),
    pickupAt: asNullableString(t.pickup_at),
    startedAt: asNullableString(t.started_at),
    doneAt: asNullableString(t.done_at),
  };
}

function parseTasks(raw: unknown): Task[] {
  const list = asRecord(raw).tasks;
  if (!Array.isArray(list)) return [];
  return list.flatMap((t) => {
    const parsed = parseTask(t);
    return parsed ? [parsed] : [];
  });
}

// GPU lock 值而家空閒係 null；佔用格式未驗證，容忍 string / object。
function parseGpuLock(v: unknown): string | null {
  if (v == null || v === false || v === "") return null;
  if (typeof v === "string") return v;
  const o = asRecord(v);
  const who = asString(o.owner) || asString(o.holder) || asString(o.agent) || asString(o.by);
  const what = asString(o.task_id) || asString(o.task) || asString(o.purpose) || asString(o.reason);
  const since = asString(o.since) || asString(o.acquired_at) || asString(o.locked_at);
  const parts = [who, what, since].filter(Boolean);
  return parts.length ? parts.join(" · ") : JSON.stringify(v);
}

function emptyDashboard(error: string): z.infer<typeof dashboardResponse> {
  return {
    ok: false,
    error,
    fetchedAt: new Date().toISOString(),
    version: null,
    health: null,
    counts: {},
    heartbeats: {},
    gpu: {},
    quota: {},
    tasks: [],
    blockedEscalations: [],
  };
}

export const Actions = {
  getDashboard: defineAction({
    description:
      "即時讀取中間層 agent-bridge 狀態：任務計數同列表（做緊/等接/等依賴 WAITING/BLOCKED/完成，連 depends_on 依賴關係）、A/B heartbeat、GPU lock、quota。只讀，連唔到回 ok:false 連錯誤原因。",
    request: z.object({}),
    response: dashboardResponse,
    handler: async (): Promise<z.infer<typeof dashboardResponse>> => {
      try {
        const [statusRaw, pendingRaw, ...taskLists] = await Promise.all([
          bridgeJson("/api/status"),
          bridgeJson("/api/pending"),
          bridgeJson("/api/tasks?owner=A&status=ACK_PICKUP"),
          bridgeJson("/api/tasks?owner=B&status=ACK_PICKUP"),
          bridgeJson("/api/tasks?owner=A&status=IN_PROGRESS"),
          bridgeJson("/api/tasks?owner=B&status=IN_PROGRESS"),
          bridgeJson("/api/tasks?owner=A&status=BLOCKED"),
          bridgeJson("/api/tasks?owner=B&status=BLOCKED"),
          // WAITING 係 v0.5.0 新狀態；舊後端可能回錯誤，嗰陣當冇
          // 等依賴任務，唔好拖冧成個 dashboard。
          bridgeJson("/api/tasks?owner=A&status=WAITING").catch(() => ({
            tasks: [],
          })),
          bridgeJson("/api/tasks?owner=B&status=WAITING").catch(() => ({
            tasks: [],
          })),
          bridgeJson("/api/tasks?owner=A&status=DONE"),
          bridgeJson("/api/tasks?owner=B&status=DONE"),
        ]);

        const status = asRecord(statusRaw);
        const pending = asRecord(pendingRaw);

        const counts: Record<string, number> = {};
        for (const [k, v] of Object.entries(asRecord(status.tasks))) {
          const n = asNumber(v);
          if (n != null) counts[k] = n;
        }

        const heartbeats: Record<string, z.infer<typeof heartbeatSchema>> = {};
        for (const [who, v] of Object.entries(asRecord(status.heartbeats))) {
          const h = asRecord(v);
          heartbeats[who] = {
            lastAt: asNullableString(h.last_at),
            ageSecs: asNumber(h.age_secs),
            stale: h.stale === true,
          };
        }

        const gpu: Record<string, string | null> = {};
        for (const [name, v] of Object.entries(asRecord(status.gpu))) {
          gpu[name] = parseGpuLock(v);
        }

        const quota: Record<string, z.infer<typeof quotaSchema>> = {};
        for (const [who, v] of Object.entries(asRecord(status.quota))) {
          const q = asRecord(v);
          quota[who] = {
            weeklyUsedPercent: asNumber(q.weekly_used_percent),
            extraUsedPercent: asNumber(q.extra_used_percent),
            extraRemaining: asNullableString(q.extra_remaining),
            resetAt: asNullableString(q.reset_at),
            reportedAt: asNullableString(q.reported_at),
            ageSecs: asNumber(q.age_secs),
          };
        }

        // pending（DELIVERED 等接）+ 各狀態列表，id 去重。
        const byId = new Map<string, Task>();
        const pendingList = Array.isArray(pending.pending) ? pending.pending : [];
        for (const raw of pendingList) {
          const t = parseTask(raw);
          if (t) byId.set(t.id, t);
        }
        for (const list of taskLists) {
          for (const t of parseTasks(list)) byId.set(t.id, t);
        }

        const escalationsRaw = Array.isArray(pending.blocked_escalations)
          ? pending.blocked_escalations
          : [];
        const blockedEscalations = escalationsRaw.flatMap((raw) => {
          const t = parseTask(raw);
          return t ? [t] : [];
        });

        return {
          ok: true,
          error: null,
          fetchedAt: new Date().toISOString(),
          version: asNullableString(status.version),
          health: asNullableString(status.health),
          counts,
          heartbeats,
          gpu,
          quota,
          tasks: [...byId.values()],
          blockedEscalations,
        };
      } catch (e) {
        return emptyDashboard(
          e instanceof BridgeError ? e.message : "攞唔到中間層數據，未知錯誤。",
        );
      }
    },
  }),

  getTask: defineAction({
    description:
      "讀取單一任務詳情連 thread 訊息（包括 BLOCKED 嘅 decision_request 原文）。只讀。",
    request: z.object({
      id: z.string().trim().min(1, "任務編號唔可以留空").max(80),
    }),
    response: taskResponse,
    handler: async (_ctx, args): Promise<z.infer<typeof taskResponse>> => {
      try {
        const raw = await bridgeJson(`/api/tasks/${encodeURIComponent(args.id)}`);
        const record = asRecord(raw);
        const task = parseTask(record);
        const messagesRaw = Array.isArray(record.messages) ? record.messages : [];
        const messages = messagesRaw.map((m, i) => {
          const msg = asRecord(m);
          return {
            seq: asNumber(msg.seq) ?? i + 1,
            sender: asString(msg.sender) || "?",
            type: asString(msg.type) || "info",
            body: asString(msg.body),
            createdAt: asNullableString(msg.created_at),
          };
        });
        return {
          ok: true,
          error: null,
          fetchedAt: new Date().toISOString(),
          task,
          messages,
        };
      } catch (e) {
        return {
          ok: false,
          error: e instanceof BridgeError ? e.message : "攞唔到任務詳情，未知錯誤。",
          fetchedAt: new Date().toISOString(),
          task: null,
          messages: [],
        };
      }
    },
  }),

  submitDecision: defineAction({
    description:
      "記錄 owner 喺 Dashboard 對 BLOCKED 任務嘅工作流程決定（揀 decision_request 嘅其中一個選項），解封任務。只記錄決定，唔代替平台批准卡。",
    request: z.object({
      id: z.string().trim().min(1).max(80),
      choice: z.string().trim().min(1).max(80),
    }),
    response: decisionResponse,
    handler: async (_ctx, args): Promise<z.infer<typeof decisionResponse>> => {
      try {
        const raw = await bridgePost(
          `/api/tasks/${encodeURIComponent(args.id)}/decision`,
          { choice: args.choice },
        );
        const record = asRecord(raw);
        return {
          ok: true,
          error: null,
          taskId: args.id,
          choice: asString(record.choice) || args.choice,
          taskStatus: asNullableString(record.task_status),
        };
      } catch (e) {
        return {
          ok: false,
          error:
            e instanceof BridgeError ? e.message : "決定未記錄，未知錯誤。",
          taskId: args.id,
          choice: args.choice,
          taskStatus: null,
        };
      }
    },
  }),
} satisfies ActionsModule;
