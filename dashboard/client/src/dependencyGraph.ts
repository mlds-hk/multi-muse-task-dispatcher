// 依賴圖（DAG）分層邏輯：只顯示有依賴關係嘅任務，按依賴深度分層，
// 上游喺上、下游喺下，同一層可以平行做。純函數，方便獨立驗證。

export type DependencyTask = {
  id: string;
  title: string;
  owner: string;
  status: string;
  dependsOn: string[];
  waitingOn: { id: string; title: string; status: string }[];
  updatedAt: string | null;
};

export type GraphNode = {
  id: string;
  title: string;
  owner: string | null;
  status: string;
  dependsOn: string[];
  waitingOn: DependencyTask["waitingOn"];
  updatedAt: string | null;
};

function effectiveDeps(task: DependencyTask): string[] {
  return [
    ...new Set([...task.dependsOn, ...task.waitingOn.map((w) => w.id)]),
  ].filter((id) => id !== task.id);
}

const GRAPH_STATUS_ORDER: Record<string, number> = {
  BLOCKED: 0,
  IN_PROGRESS: 1,
  WAITING: 2,
  ACK_PICKUP: 3,
  DELIVERED: 4,
  DONE: 5,
  UNKNOWN: 6,
};

export function buildDependencyLayers(tasks: DependencyTask[]): GraphNode[][] {
  const dependedOn = new Set(tasks.flatMap((t) => effectiveDeps(t)));
  const involved = tasks.filter(
    (t) => effectiveDeps(t).length > 0 || dependedOn.has(t.id),
  );
  if (involved.length === 0) return [];

  const nodes = new Map<string, GraphNode>();
  for (const t of involved) {
    nodes.set(t.id, {
      id: t.id,
      title: t.title,
      owner: t.owner,
      status: t.status,
      dependsOn: effectiveDeps(t),
      waitingOn: t.waitingOn,
      updatedAt: t.updatedAt,
    });
  }
  // 上游唔喺已載入列表（例如完成咗好耐）：用 waitingOn 嘅
  // title/status 補返做節點，冇資料就顯示 id + 未載入，唔留空。
  const waitingInfo = new Map<string, DependencyTask["waitingOn"][number]>();
  for (const t of tasks) {
    for (const w of t.waitingOn) {
      if (!waitingInfo.has(w.id)) waitingInfo.set(w.id, w);
    }
  }
  for (const t of involved) {
    for (const depId of effectiveDeps(t)) {
      if (!nodes.has(depId)) {
        const info = waitingInfo.get(depId);
        nodes.set(depId, {
          id: depId,
          title: info?.title ?? depId,
          owner: null,
          status: info?.status ?? "UNKNOWN",
          dependsOn: [],
          waitingOn: [],
          updatedAt: null,
        });
      }
    }
  }

  // 深度 = 最深上游 + 1；visiting 防禦循環依賴（後端設計上唔會發生）。
  const depthMemo = new Map<string, number>();
  const depthOf = (id: string, visiting: Set<string>): number => {
    const memo = depthMemo.get(id);
    if (memo != null) return memo;
    const node = nodes.get(id);
    if (!node || node.dependsOn.length === 0 || visiting.has(id)) return 0;
    visiting.add(id);
    const depth =
      1 + Math.max(...node.dependsOn.map((dep) => depthOf(dep, visiting)));
    visiting.delete(id);
    depthMemo.set(id, depth);
    return depth;
  };

  const layers: GraphNode[][] = [];
  for (const node of nodes.values()) {
    const depth = depthOf(node.id, new Set());
    const layer = layers[depth] ?? [];
    layer.push(node);
    layers[depth] = layer;
  }
  // 循環依賴會令深度跳號、layers 有空洞，先壓實先排序。
  const compact = layers.filter(
    (layer): layer is GraphNode[] => !!layer && layer.length > 0,
  );
  for (const layer of compact) {
    layer.sort(
      (a, b) =>
        (GRAPH_STATUS_ORDER[a.status] ?? 7) -
          (GRAPH_STATUS_ORDER[b.status] ?? 7) ||
        (b.updatedAt ?? "").localeCompare(a.updatedAt ?? "") ||
        a.title.localeCompare(b.title),
    );
  }
  return compact;
}
