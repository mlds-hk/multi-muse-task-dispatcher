#!/usr/bin/env python3
"""Multi-Muse Task Dispatcher — SelfHost middleware (dispatch desk).

Agent IDs are "A" and "B": map them to your own two assistants.

零依賴 Python stdlib + SQLite。職責：
- 任務隊列 + ACK 狀態機（WAITING→DELIVERED→ACK_PICKUP→IN_PROGRESS→DONE/BLOCKED）
- DAG 任務依賴（depends_on）：上游未 DONE 先 WAITING，全部完成自動放行
- 每任務 message thread（question/answer/info/decision_request/decision）
- 問答回合上限超限自動 BLOCKED 等 owner 拍板；decision 訊息解封
- GPU lock（GPU0/GPU1）A/B 共用協調
- checker heartbeat 記錄 + 逾時 watchdog
- self-update：由你自己設定嘅 UPDATE_SOURCE_URL 拉 app.py，備份、換版、exit 75 重啟；
  crash-loop 由 wrapper.py 自動 rollback。沙盒可用 UPDATE_SOURCE_FILE 本地模擬。

存取模式：只 bind 你指定嘅私人網絡 IP（預設 127.0.0.1）、
source-IP allowlist 分辨 agent A / B，正常存取唔用 token；
update/rollback 只准 agent A 觸發。喚醒層（checker）喺 checker/ 目錄。
"""
import html
import json
import os
import re
import shutil
import sqlite3
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.5.2"
RESTART_EXIT_CODE = 75
AGENTS = ("A", "B")
MSG_TYPES = ("question", "answer", "info", "decision_request", "decision")
STATUSES = ("WAITING", "DELIVERED", "ACK_PICKUP", "IN_PROGRESS", "DONE",
            "BLOCKED")
GPU_RESOURCES = ("GPU0", "GPU1")


def now_ts():
    return time.time()


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


class BridgeError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _int_env(name, default, lo, hi):
    raw = os.environ.get(name, "")
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SystemExit(f"{name} must be an integer, got {raw!r}")
    if not lo <= value <= hi:
        raise SystemExit(f"{name} must be {lo}..{hi}, got {value}")
    return value


class Config:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.bind_host = env.get("BIND_HOST", "127.0.0.1")
        self.port = _int_env("BRIDGE_PORT", 8790, 1, 65535) if env is os.environ else int(env.get("BRIDGE_PORT", 8790))
        self.data_dir = env.get("DATA_DIR", "/data")
        self.agent_ips = {}
        for agent in AGENTS:
            ip = env.get(f"AGENT_{agent}_IP", "").strip()
            if ip:
                self.agent_ips[ip] = agent
        self.max_qa_rounds = int(env.get("MAX_QA_ROUNDS", 3))
        if not 1 <= self.max_qa_rounds <= 20:
            raise SystemExit("MAX_QA_ROUNDS must be 1..20")
        self.max_messages_per_task = int(env.get("MAX_MESSAGES_PER_TASK", 50))
        if not 5 <= self.max_messages_per_task <= 500:
            raise SystemExit("MAX_MESSAGES_PER_TASK must be 5..500")
        self.max_tasks_per_day = int(env.get("MAX_TASKS_PER_DAY_PER_AGENT", 20))
        if not 1 <= self.max_tasks_per_day <= 200:
            raise SystemExit("MAX_TASKS_PER_DAY_PER_AGENT must be 1..200")
        self.pickup_timeout_secs = int(env.get("PICKUP_TIMEOUT_SECS", 900))
        self.progress_timeout_secs = int(env.get("PROGRESS_TIMEOUT_SECS", 86400))
        self.heartbeat_stale_secs = int(env.get("HEARTBEAT_STALE_SECS", 240))
        # Self-update source: full URL of the raw app.py in YOUR repo
        # (Gitea/GitHub raw URL). No default: unset = self-update disabled.
        self.update_source_url = env.get("UPDATE_SOURCE_URL", "").strip()
        self.update_token = env.get("UPDATE_TOKEN", "")
        # Authorization scheme for UPDATE_TOKEN: "token" (Gitea) or
        # "Bearer" (GitHub). Only used when UPDATE_TOKEN is set.
        self.update_auth_scheme = env.get("UPDATE_AUTH_SCHEME", "token")
        self.update_source_file = env.get("UPDATE_SOURCE_FILE", "")
        # Extra source networks allowed to view the read-only dashboard,
        # comma-separated CIDRs (e.g. your VPN range). Agent IPs always can.
        self.dashboard_cidrs = [c.strip() for c in
                                env.get("DASHBOARD_ALLOWED_CIDRS", "").split(",")
                                if c.strip()]


class Bridge:
    """Core logic, HTTP-independent so sandbox tests can drive it directly."""

    def __init__(self, db_path, config, clock=now_ts):
        self.config = config
        self.clock = clock
        self.lock = threading.RLock()
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self._init_db()

    def _init_db(self):
        with self.lock, self.db:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks(
              id TEXT PRIMARY KEY, title TEXT NOT NULL, owner TEXT NOT NULL,
              created_by TEXT NOT NULL, background TEXT DEFAULT '',
              goal TEXT DEFAULT '', boundaries TEXT DEFAULT '',
              deliverables TEXT DEFAULT '', criteria TEXT DEFAULT '',
              status TEXT NOT NULL, blocked_reason TEXT DEFAULT '',
              qa_rounds INTEGER NOT NULL DEFAULT 0,
              result TEXT DEFAULT '',
              origin_chat_id TEXT DEFAULT '', origin_chat_title TEXT DEFAULT '',
              created_at REAL NOT NULL, updated_at REAL NOT NULL,
              delivered_at REAL, pickup_at REAL, started_at REAL, done_at REAL);
            CREATE TABLE IF NOT EXISTS task_deps(
              task_id TEXT NOT NULL, depends_on_id TEXT NOT NULL,
              PRIMARY KEY(task_id, depends_on_id));
            CREATE TABLE IF NOT EXISTS messages(
              seq INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
              sender TEXT NOT NULL, type TEXT NOT NULL, body TEXT NOT NULL,
              created_at REAL NOT NULL,
              reported_at REAL, reported_by TEXT DEFAULT '',
              options TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS heartbeats(
              agent TEXT PRIMARY KEY, last_at REAL NOT NULL, detail TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS gpu_locks(
              resource TEXT PRIMARY KEY, agent TEXT NOT NULL,
              purpose TEXT DEFAULT '', acquired_at REAL NOT NULL,
              expires_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS quota(
              agent TEXT PRIMARY KEY, weekly_used_percent REAL,
              extra_used_percent REAL, extra_remaining TEXT DEFAULT '',
              reset_at TEXT DEFAULT '', reported_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS events(
              seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
              detail TEXT DEFAULT '', created_at REAL NOT NULL);
            """)
            self._migrate_reporting()

    def _migrate_reporting(self):
        """Origin chat + reported flag.
        Existing DBs get columns added in place; task/message rows are
        never dropped. Historical messages of DONE tasks are pre-marked
        reported so the queue does not flood; messages of still-active
        tasks stay unreported so their progress gets reported once."""
        def cols(table):
            return {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
        added = False
        for table, col, ddl in (
                ("tasks", "origin_chat_id", "TEXT DEFAULT ''"),
                ("tasks", "origin_chat_title", "TEXT DEFAULT ''"),
                ("tasks", "delivered_at", "REAL"),
                ("messages", "reported_at", "REAL"),
                ("messages", "reported_by", "TEXT DEFAULT ''")):
            if col not in cols(table):
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
                added = True
        if "options" not in cols("messages"):
            # v0.5.2: structured decision options (JSON list) on
            # decision_request messages, for Dashboard decision buttons.
            self.db.execute(
                "ALTER TABLE messages ADD COLUMN options TEXT DEFAULT ''")
        if added:
            self.db.execute(
                "UPDATE messages SET reported_at=created_at, "
                "reported_by='migration' WHERE reported_at IS NULL AND "
                "task_id IN (SELECT id FROM tasks WHERE status='DONE')")

    # ---------- helpers ----------
    def _event(self, kind, detail=""):
        self.db.execute("INSERT INTO events(kind,detail,created_at) VALUES(?,?,?)",
                        (kind, detail, self.clock()))

    def _task_row(self, task_id):
        row = self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise BridgeError(404, f"task not found: {task_id}")
        return row

    def _deps(self, task_id):
        """(depends_on ids, waiting_on [{id,title,status}] not yet DONE)."""
        rows = self.db.execute(
            "SELECT t.id,t.title,t.status FROM task_deps d "
            "JOIN tasks t ON t.id=d.depends_on_id WHERE d.task_id=? "
            "ORDER BY t.created_at, t.id", (task_id,)).fetchall()
        depends_on = [r["id"] for r in rows]
        waiting_on = [{"id": r["id"], "title": r["title"],
                       "status": r["status"]}
                      for r in rows if r["status"] != "DONE"]
        return depends_on, waiting_on

    def _task_dict(self, row):
        d = dict(row)
        for k in ("created_at", "updated_at", "delivered_at", "pickup_at",
                  "started_at", "done_at"):
            d[k] = iso(d[k]) if d.get(k) else None
        d["depends_on"], d["waiting_on"] = self._deps(d["id"])
        d["decision_options"] = self._decision_options(d["id"], d["status"])
        return d

    def _decision_options(self, task_id, status):
        """Structured options from the latest decision_request, only
        while the task is BLOCKED awaiting that decision (v0.5.2)."""
        if status != "BLOCKED":
            return []
        row = self.db.execute(
            "SELECT options FROM messages WHERE task_id=? "
            "AND type='decision_request' ORDER BY seq DESC LIMIT 1",
            (task_id,)).fetchone()
        if row is None or not row["options"]:
            return []
        try:
            opts = json.loads(row["options"])
        except json.JSONDecodeError:
            return []
        return opts if isinstance(opts, list) else []

    def _set_status(self, task_id, status, blocked_reason=""):
        t = self.clock()
        self.db.execute(
            "UPDATE tasks SET status=?, blocked_reason=?, updated_at=? WHERE id=?",
            (status, blocked_reason, t, task_id))

    # ---------- tasks ----------
    def create_task(self, creator, data):
        title = (data.get("title") or "").strip()
        owner = data.get("owner") or ("B" if creator == "A" else "A")
        if not title:
            raise BridgeError(400, "title is required")
        if owner not in AGENTS:
            raise BridgeError(400, "owner must be A or B")
        depends_on = data.get("depends_on") or []
        if not isinstance(depends_on, list) or any(
                not isinstance(v, str) or not v.strip() for v in depends_on):
            raise BridgeError(400, "depends_on must be a list of task ids")
        depends_on = list(dict.fromkeys(v.strip() for v in depends_on))
        if len(depends_on) > 20:
            raise BridgeError(400, "depends_on limit is 20")
        t = self.clock()
        day = datetime.fromtimestamp(t, timezone.utc).strftime("%Y%m%d")
        with self.lock, self.db:
            dup = self.db.execute(
                "SELECT id FROM tasks WHERE title=? AND owner=? "
                "AND status!='DONE' LIMIT 1", (title, owner)).fetchone()
            if dup:
                raise BridgeError(409, f"duplicate active task {dup['id']}")
            made = self.db.execute(
                "SELECT COUNT(*) c FROM tasks WHERE created_by=? "
                "AND created_at>=?", (creator, t - 86400)).fetchone()["c"]
            if made >= self.config.max_tasks_per_day:
                raise BridgeError(429, "daily task creation limit reached")
            # Dependencies may only point at already-existing tasks, so a
            # cycle is impossible by construction (no cycle check needed).
            dep_statuses = []
            for dep_id in depends_on:
                dep = self.db.execute(
                    "SELECT status FROM tasks WHERE id=?", (dep_id,)).fetchone()
                if dep is None:
                    raise BridgeError(400, f"depends_on task not found: {dep_id}")
                dep_statuses.append(dep["status"])
            waiting = any(s != "DONE" for s in dep_statuses)
            status = "WAITING" if waiting else "DELIVERED"
            n = self.db.execute(
                "SELECT COUNT(*) c FROM tasks WHERE id LIKE ?", (f"TASK-{day}-%",)
            ).fetchone()["c"] + 1
            task_id = f"TASK-{day}-{n:03d}"
            self.db.execute(
                """INSERT INTO tasks(id,title,owner,created_by,background,goal,
                   boundaries,deliverables,criteria,origin_chat_id,
                   origin_chat_title,status,created_at,updated_at,delivered_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (task_id, title, owner, creator, data.get("background", ""),
                 data.get("goal", ""), data.get("boundaries", ""),
                 data.get("deliverables", ""), data.get("criteria", ""),
                 str(data.get("origin_chat_id", ""))[:128],
                 str(data.get("origin_chat_title", ""))[:200],
                 status, t, t, None if waiting else t))
            for dep_id in depends_on:
                self.db.execute(
                    "INSERT INTO task_deps(task_id,depends_on_id) VALUES(?,?)",
                    (task_id, dep_id))
            self._event("task_created", f"{task_id} by {creator} owner {owner}"
                        + (f" waiting on {','.join(depends_on)}" if waiting else ""))
            return self._task_dict(self._task_row(task_id))

    def get_task(self, task_id):
        with self.lock:
            task = self._task_dict(self._task_row(task_id))
            msgs = self.db.execute(
                "SELECT seq,sender,type,body,created_at,reported_at,"
                "reported_by,options FROM messages WHERE task_id=? "
                "ORDER BY seq",
                (task_id,)).fetchall()
            task["messages"] = [
                {**dict(m), "created_at": iso(m["created_at"]),
                 "options": json.loads(m["options"]) if m["options"] else [],
                 "reported_at": iso(m["reported_at"]) if m["reported_at"] else None}
                for m in msgs]
            return task

    def delete_task(self, agent, task_id):
        """Admin-only hard delete: removes the task, its thread
        messages and both sides of its dependency rows in one
        transaction. Only agent A."""
        if agent != "A":
            raise BridgeError(403, "delete only agent A can trigger")
        with self.lock, self.db:
            row = self._task_row(task_id)
            title = row["title"]
            msgs = self.db.execute(
                "DELETE FROM messages WHERE task_id=?", (task_id,)).rowcount
            deps = self.db.execute(
                "DELETE FROM task_deps WHERE task_id=? OR depends_on_id=?",
                (task_id, task_id)).rowcount
            self.db.execute("DELETE FROM tasks WHERE id=?", (task_id,))
            self._event("task_deleted", f"{task_id} by {agent}")
            return {"deleted": task_id, "title": title,
                    "messages_deleted": msgs, "deps_deleted": deps}

    def list_tasks(self, status=None, owner=None):
        q, args = "SELECT * FROM tasks WHERE 1=1", []
        if status:
            q += " AND status=?"; args.append(status)
        if owner:
            q += " AND owner=?"; args.append(owner)
        q += " ORDER BY created_at"
        with self.lock:
            return [self._task_dict(r) for r in self.db.execute(q, args).fetchall()]

    def _status_message(self, agent, task_id, body):
        """Status changes (pickup/start/done/block) land in the thread as
        info messages so they enter the reporting queue like milestones;
        the creator agent reports them to the owner in the origin chat and
        marks them reported. Exempt from the per-task message cap."""
        self.db.execute(
            "INSERT INTO messages(task_id,sender,type,body,created_at) "
            "VALUES(?,?,'info',?,?)", (task_id, agent, body, self.clock()))

    def set_origin(self, agent, task_id, data):
        with self.lock, self.db:
            row = self._task_row(task_id)
            if agent not in (row["created_by"], "A"):
                raise BridgeError(403, "only the creator or agent A sets origin")
            self.db.execute(
                "UPDATE tasks SET origin_chat_id=?, origin_chat_title=?, "
                "updated_at=? WHERE id=?",
                (str(data.get("origin_chat_id", ""))[:128],
                 str(data.get("origin_chat_title", ""))[:200],
                 self.clock(), task_id))
            return self._task_dict(self._task_row(task_id))

    def reporting_queue(self, agent):
        """Unreported thread items for tasks this agent dispatched.
        Covers owner milestones/questions/decision_requests, status
        changes, and the dispatcher's own answers (A answering B must also be reported
        back). Chat decision messages are pre-reported because the
        owner already made that decision in chat; Dashboard decisions
        stay unreported so the dispatcher learns the outcome."""
        with self.lock:
            rows = self.db.execute(
                "SELECT m.seq,m.task_id,m.sender,m.type,m.body,m.created_at,"
                "t.title,t.status,t.owner,t.origin_chat_id,"
                "t.origin_chat_title FROM messages m "
                "JOIN tasks t ON t.id=m.task_id "
                "WHERE t.created_by=? AND m.reported_at IS NULL "
                "ORDER BY m.seq", (agent,)).fetchall()
            items = [{**dict(r), "created_at": iso(r["created_at"])}
                     for r in rows]
            return {"agent": agent, "unreported_count": len(items),
                    "items": items}

    def reporting_mark(self, agent, message_ids):
        if not isinstance(message_ids, list) or not message_ids:
            raise BridgeError(400, "message_ids must be a non-empty list")
        ids = []
        for v in message_ids:
            try:
                ids.append(int(v))
            except (TypeError, ValueError):
                raise BridgeError(400, f"bad message id {v!r}")
        with self.lock, self.db:
            marks = ",".join("?" * len(ids))
            cur = self.db.execute(
                f"UPDATE messages SET reported_at=?, reported_by=? "
                f"WHERE seq IN ({marks}) AND reported_at IS NULL AND "
                f"task_id IN (SELECT id FROM tasks WHERE created_by=?)",
                [self.clock(), agent, *ids, agent])
            marked = cur.rowcount
        return {"marked": marked,
                "remaining": self.reporting_queue(agent)["unreported_count"]}

    def pending_for(self, agent):
        """Checker poll: records heartbeat, returns work waiting for agent."""
        self.heartbeat(agent, "pending-poll")
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM tasks WHERE owner=? AND status='DELIVERED' "
                "ORDER BY created_at", (agent,)).fetchall()
            blocked = self.db.execute(
                "SELECT * FROM tasks WHERE status='BLOCKED' ORDER BY updated_at"
            ).fetchall() if agent == "A" else []
            return {"agent": agent,
                    "pending": [self._task_dict(r) for r in rows],
                    "blocked_escalations": [self._task_dict(r) for r in blocked]}

    def _release_dependents(self, agent, done_task_id):
        """After an upstream task is DONE, release WAITING downstream tasks
        whose dependencies are now all DONE. Each releases exactly once
        (status flips WAITING→DELIVERED), with a thread status message so
        the dispatcher reports it and the checker wakes the owner."""
        t = self.clock()
        rows = self.db.execute(
            "SELECT t.id FROM tasks t JOIN task_deps d ON d.task_id=t.id "
            "WHERE d.depends_on_id=? AND t.status='WAITING'",
            (done_task_id,)).fetchall()
        for r in rows:
            _, waiting_on = self._deps(r["id"])
            if waiting_on:
                continue
            self.db.execute(
                "UPDATE tasks SET status='DELIVERED', delivered_at=?, "
                "updated_at=? WHERE id=? AND status='WAITING'",
                (t, t, r["id"]))
            self._status_message(agent, r["id"],
                                 "【狀態】依賴完成，已放行接工")
            self._event("task_released",
                        f"{r['id']} released after {done_task_id} DONE")

    def transition(self, agent, task_id, action, data=None):
        data = data or {}
        with self.lock, self.db:
            row = self._task_row(task_id)
            status, owner = row["status"], row["owner"]
            t = self.clock()
            if action == "pickup":
                if agent != owner:
                    raise BridgeError(403, "only the owner can pickup")
                if status != "DELIVERED":
                    raise BridgeError(409, f"cannot pickup from {status}")
                self.db.execute(
                    "UPDATE tasks SET status='ACK_PICKUP', pickup_at=?, "
                    "updated_at=? WHERE id=?", (t, t, task_id))
            elif action == "start":
                if agent != owner:
                    raise BridgeError(403, "only the owner can start")
                if status != "ACK_PICKUP":
                    raise BridgeError(409, f"cannot start from {status}")
                self.db.execute(
                    "UPDATE tasks SET status='IN_PROGRESS', started_at=?, "
                    "updated_at=? WHERE id=?", (t, t, task_id))
            elif action == "done":
                if agent != owner:
                    raise BridgeError(403, "only the owner can mark done")
                if status not in ("ACK_PICKUP", "IN_PROGRESS"):
                    raise BridgeError(409, f"cannot finish from {status}")
                self.db.execute(
                    "UPDATE tasks SET status='DONE', done_at=?, result=?, "
                    "updated_at=? WHERE id=?",
                    (t, data.get("result", ""), t, task_id))
            elif action == "block":
                if status == "DONE":
                    raise BridgeError(409, "task already DONE")
                self._set_status(task_id, "BLOCKED",
                                 data.get("reason", "DECISION_NEEDED"))
            else:
                raise BridgeError(400, f"unknown action {action}")
            labels = {"pickup": "已 pickup", "start": "已開始做",
                      "done": "已完成", "block": "已 BLOCKED"}
            extra = ""
            if action == "done" and data.get("result"):
                extra = f"：{data['result']}"
            if action == "block":
                extra = f"（{data.get('reason', 'DECISION_NEEDED')}）"
            self._status_message(agent, task_id,
                                 f"【狀態】{labels[action]}{extra}")
            self._event(f"task_{action}", f"{task_id} by {agent}")
            if action == "done":
                self._release_dependents(agent, task_id)
            return self._task_dict(self._task_row(task_id))

    # ---------- thread ----------
    def post_message(self, agent, task_id, mtype, body, options=None):
        if mtype not in MSG_TYPES:
            raise BridgeError(400, f"type must be one of {MSG_TYPES}")
        if not (body or "").strip():
            raise BridgeError(400, "body is required")
        options = self._validate_options(mtype, options)
        with self.lock, self.db:
            row = self._task_row(task_id)
            if row["status"] == "DONE" and mtype != "info":
                raise BridgeError(409, "task DONE; only info messages allowed")
            msg_count = self.db.execute(
                "SELECT COUNT(*) c FROM messages WHERE task_id=?",
                (task_id,)).fetchone()["c"]
            if msg_count >= self.config.max_messages_per_task and mtype != "decision":
                self._set_status(task_id, "BLOCKED", "MESSAGE_LIMIT")
                self._status_message(agent, task_id,
                                     "【狀態】已 BLOCKED（MESSAGE_LIMIT）")
                self.db.commit()
                raise BridgeError(429, "message limit reached; task BLOCKED")
            t = self.clock()
            # decision = owner already decided in chat; nothing to report.
            rep_at, rep_by = (t, agent) if mtype == "decision" else (None, "")
            cur = self.db.execute(
                "INSERT INTO messages(task_id,sender,type,body,created_at,"
                "reported_at,reported_by,options) VALUES(?,?,?,?,?,?,?,?)",
                (task_id, agent, mtype, body, t, rep_at, rep_by,
                 json.dumps(options, ensure_ascii=False) if options else ""))
            seq = cur.lastrowid
            escalated = None
            if mtype == "question":
                rounds = row["qa_rounds"] + 1
                self.db.execute(
                    "UPDATE tasks SET qa_rounds=?, updated_at=? WHERE id=?",
                    (rounds, t, task_id))
                if rounds > self.config.max_qa_rounds:
                    self._set_status(task_id, "BLOCKED", "QA_LIMIT")
                    escalated = "QA_LIMIT"
            elif mtype == "decision_request":
                self._set_status(task_id, "BLOCKED", "DECISION_NEEDED")
                escalated = "DECISION_NEEDED"
            elif mtype == "decision":
                # Owner decision recorded by A (or B): unblock, reset rounds.
                if row["status"] == "BLOCKED":
                    self._unblock(row, t)
            self._event("message", f"{task_id} {agent} {mtype}")
            if escalated:
                self._event("escalate_owner", f"{task_id} {escalated}")
            task = self._task_dict(self._task_row(task_id))
            return {"seq": seq, "task_id": task_id, "sender": agent,
                    "type": mtype, "escalated": escalated,
                    "task_status": task["status"],
                    "blocked_reason": task["blocked_reason"]}

    @staticmethod
    def _validate_options(mtype, options):
        """Structured decision options (v0.5.2): decision_request only,
        2-6 non-empty strings, each <=80 chars. Returns cleaned list."""
        if options is None:
            return []
        if mtype != "decision_request":
            raise BridgeError(400, "options only allowed on decision_request")
        if not isinstance(options, list) or not 2 <= len(options) <= 6:
            raise BridgeError(400, "options must be a list of 2-6 strings")
        cleaned = []
        for v in options:
            if not isinstance(v, str) or not v.strip() or len(v.strip()) > 80:
                raise BridgeError(
                    400, "each option must be a non-empty string <=80 chars")
            cleaned.append(v.strip())
        if len(set(cleaned)) != len(cleaned):
            raise BridgeError(400, "options must be unique")
        return cleaned

    def _unblock(self, row, t):
        """Resume a BLOCKED task after a decision (chat or Dashboard):
        back to where it was, WAITING if deps unmet and not picked up,
        QA rounds reset. Caller holds lock+transaction."""
        task_id = row["id"]
        _, waiting_on = self._deps(task_id)
        resume = "IN_PROGRESS" if row["started_at"] else (
            "ACK_PICKUP" if row["pickup_at"] else (
                "WAITING" if waiting_on else "DELIVERED"))
        delivered_at = row["delivered_at"]
        if resume == "DELIVERED" and not delivered_at:
            delivered_at = t
        self.db.execute(
            "UPDATE tasks SET status=?, blocked_reason='', "
            "qa_rounds=0, delivered_at=?, updated_at=? WHERE id=?",
            (resume, delivered_at, t, task_id))
        return resume

    def decide(self, agent, task_id, choice):
        """Dashboard decision button: the owner picks one of the
        decision_request options in the Dashboard instead of chat.
        Records a decision message that is NOT pre-reported, so it
        enters the reporting queue and the dispatcher learns the
        outcome. This records a workflow decision only; it does not
        replace platform approval cards."""
        if not isinstance(choice, str) or not choice.strip():
            raise BridgeError(400, "choice is required")
        choice = choice.strip()
        with self.lock, self.db:
            row = self._task_row(task_id)
            if row["status"] != "BLOCKED":
                raise BridgeError(
                    409, f"cannot decide from {row['status']}; not BLOCKED")
            options = self._decision_options(task_id, row["status"])
            if options and choice not in options:
                raise BridgeError(400, f"choice must be one of {options}")
            t = self.clock()
            cur = self.db.execute(
                "INSERT INTO messages(task_id,sender,type,body,created_at,"
                "reported_at,reported_by,options) "
                "VALUES(?,?,'decision',?,?,NULL,'','')",
                (task_id, agent,
                 f"Owner decided via Dashboard: {choice}", t))
            resume = self._unblock(row, t)
            self._event("dashboard_decision", f"{task_id} {choice} by {agent}")
            task = self._task_dict(self._task_row(task_id))
            return {"seq": cur.lastrowid, "task_id": task_id,
                    "choice": choice, "task_status": resume,
                    "decision_options": task["decision_options"]}

    # ---------- heartbeat / watchdog ----------
    def heartbeat(self, agent, detail=""):
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO heartbeats(agent,last_at,detail) VALUES(?,?,?) "
                "ON CONFLICT(agent) DO UPDATE SET last_at=excluded.last_at, "
                "detail=excluded.detail", (agent, self.clock(), detail))
        return {"agent": agent, "at": iso(self.clock())}

    def report_quota(self, agent, data):
        def num(k):
            v = data.get(k)
            return None if v is None else float(v)
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO quota(agent,weekly_used_percent,extra_used_percent,"
                "extra_remaining,reset_at,reported_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(agent) DO UPDATE SET "
                "weekly_used_percent=excluded.weekly_used_percent,"
                "extra_used_percent=excluded.extra_used_percent,"
                "extra_remaining=excluded.extra_remaining,"
                "reset_at=excluded.reset_at,reported_at=excluded.reported_at",
                (agent, num("weekly_used_percent"), num("extra_used_percent"),
                 str(data.get("extra_remaining","")), str(data.get("reset_at","")),
                 self.clock()))
        return {"agent": agent, "quota": self.quota_status()[agent]}

    def quota_status(self):
        t = self.clock()
        with self.lock:
            rows = {r["agent"]: r for r in
                    self.db.execute("SELECT * FROM quota").fetchall()}
        out = {}
        for agent in AGENTS:
            r = rows.get(agent)
            out[agent] = None if r is None else {
                "weekly_used_percent": r["weekly_used_percent"],
                "extra_used_percent": r["extra_used_percent"],
                "extra_remaining": r["extra_remaining"],
                "reset_at": r["reset_at"],
                "reported_at": iso(r["reported_at"]),
                "age_secs": round(t - r["reported_at"], 1)}
        return out

    def run_watchdog(self):
        """Timeouts: unclaimed pickup + stalled progress → BLOCKED+escalate.
        Expired GPU locks released. Returns actions taken."""
        t = self.clock()
        actions = []
        with self.lock, self.db:
            # WAITING tasks are never watchdog-blocked: they are not late,
            # they are waiting on dependencies. Pickup timeout counts from
            # delivered_at (creation or release), not created_at.
            for row in self.db.execute(
                    "SELECT * FROM tasks WHERE status='DELIVERED'").fetchall():
                since = row["delivered_at"] or row["created_at"]
                if t - since > self.config.pickup_timeout_secs:
                    self._set_status(row["id"], "BLOCKED", "TIMEOUT_PICKUP")
                    self._status_message(row["owner"], row["id"],
                                         "【狀態】已 BLOCKED（TIMEOUT_PICKUP）")
                    self._event("escalate_owner", f"{row['id']} TIMEOUT_PICKUP")
                    actions.append({"task": row["id"], "action": "TIMEOUT_PICKUP"})
            for row in self.db.execute(
                    "SELECT * FROM tasks WHERE status IN ('ACK_PICKUP','IN_PROGRESS')"
            ).fetchall():
                since = row["started_at"] or row["pickup_at"] or row["created_at"]
                if t - since > self.config.progress_timeout_secs:
                    self._set_status(row["id"], "BLOCKED", "TIMEOUT_PROGRESS")
                    self._status_message(row["owner"], row["id"],
                                         "【狀態】已 BLOCKED（TIMEOUT_PROGRESS）")
                    self._event("escalate_owner", f"{row['id']} TIMEOUT_PROGRESS")
                    actions.append({"task": row["id"], "action": "TIMEOUT_PROGRESS"})
            for row in self.db.execute(
                    "SELECT * FROM gpu_locks WHERE expires_at<?", (t,)).fetchall():
                self.db.execute("DELETE FROM gpu_locks WHERE resource=?",
                                (row["resource"],))
                self._event("gpu_lock_expired", f"{row['resource']} {row['agent']}")
                actions.append({"gpu": row["resource"], "action": "LOCK_EXPIRED"})
        return actions

    # ---------- GPU locks ----------
    def gpu_acquire(self, agent, resources, purpose="", ttl_secs=3600):
        resources = [r.upper() for r in resources]
        if not resources or any(r not in GPU_RESOURCES for r in resources):
            raise BridgeError(400, f"resources must be subset of {GPU_RESOURCES}")
        if not 60 <= int(ttl_secs) <= 86400:
            raise BridgeError(400, "ttl_secs must be 60..86400")
        t = self.clock()
        with self.lock, self.db:
            self.db.execute("DELETE FROM gpu_locks WHERE expires_at<?", (t,))
            for r in resources:
                row = self.db.execute(
                    "SELECT * FROM gpu_locks WHERE resource=?", (r,)).fetchone()
                if row and row["agent"] != agent:
                    raise BridgeError(
                        409, f"{r} held by Muse {row['agent']} "
                             f"({row['purpose']}) until {iso(row['expires_at'])}")
            for r in resources:
                self.db.execute(
                    "INSERT INTO gpu_locks(resource,agent,purpose,acquired_at,"
                    "expires_at) VALUES(?,?,?,?,?) ON CONFLICT(resource) DO "
                    "UPDATE SET agent=excluded.agent, purpose=excluded.purpose, "
                    "expires_at=excluded.expires_at",
                    (r, agent, purpose, t, t + int(ttl_secs)))
            self._event("gpu_acquire", f"{agent} {','.join(resources)} {purpose}")
            return self.gpu_status()

    def gpu_release(self, agent, resources):
        resources = [r.upper() for r in resources]
        with self.lock, self.db:
            for r in resources:
                row = self.db.execute(
                    "SELECT * FROM gpu_locks WHERE resource=?", (r,)).fetchone()
                if row and row["agent"] != agent:
                    raise BridgeError(403, f"{r} held by Muse {row['agent']}")
                self.db.execute("DELETE FROM gpu_locks WHERE resource=?", (r,))
            self._event("gpu_release", f"{agent} {','.join(resources)}")
            return self.gpu_status()

    def gpu_status(self):
        t = self.clock()
        with self.lock:
            rows = self.db.execute("SELECT * FROM gpu_locks").fetchall()
        held = {r["resource"]: {"agent": r["agent"], "purpose": r["purpose"],
                                 "expires_at": iso(r["expires_at"]),
                                 "expired": r["expires_at"] < t} for r in rows}
        return {g: held.get(g) for g in GPU_RESOURCES}

    # ---------- status / archive ----------
    def status(self, meta=None):
        meta = meta or {}
        t = self.clock()
        with self.lock:
            counts = {s: 0 for s in STATUSES}
            for r in self.db.execute(
                    "SELECT status, COUNT(*) c FROM tasks GROUP BY status"):
                counts[r["status"]] = r["c"]
            hb = {}
            for agent in AGENTS:
                row = self.db.execute(
                    "SELECT * FROM heartbeats WHERE agent=?", (agent,)).fetchone()
                hb[agent] = None if row is None else {
                    "last_at": iso(row["last_at"]),
                    "age_secs": round(t - row["last_at"], 1),
                    "stale": (t - row["last_at"]) > self.config.heartbeat_stale_secs}
        return {"service": "muse-agent-bridge", "version": VERSION,
                "commit": meta.get("current_commit"),
                "health": "ok", "time": iso(t),
                "tasks": counts, "heartbeats": hb, "gpu": self.gpu_status(),
                "quota": self.quota_status(),
                "reporting_unreported": {
                    a: self.reporting_queue(a)["unreported_count"]
                    for a in AGENTS},
                "max_qa_rounds": self.config.max_qa_rounds}

    def archive_markdown(self, task_id):
        task = self.get_task(task_id)
        lines = [f"# {task['id']} {task['title']}", "",
                 f"- Owner: Muse {task['owner']}",
                 f"- 狀態: {task['status']}"
                 + (f"（{task['blocked_reason']}）" if task["blocked_reason"] else ""),
                 f"- 建立: {task['created_at']} by Muse {task['created_by']}", ""]
        for key, label in (("background", "背景"), ("goal", "目標"),
                           ("boundaries", "界線"), ("deliverables", "交付物"),
                           ("criteria", "完成標準"), ("result", "結果")):
            if task.get(key):
                lines += [f"## {label}", "", task[key], ""]
        lines += ["## Thread", ""]
        for m in task["messages"]:
            lines.append(f"- [{m['created_at']}] Muse {m['sender']} "
                         f"({m['type']}): {m['body']}")
        return "\n".join(lines) + "\n"


# ---------- self-update ----------
def app_dir(config):
    return os.path.join(config.data_dir, "app")


def read_meta(config):
    try:
        with open(os.path.join(app_dir(config), "meta.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_meta(config, meta):
    os.makedirs(app_dir(config), exist_ok=True)
    path = os.path.join(app_dir(config), "meta.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def fetch_update_source(config):
    """Returns (source_bytes, commit). Sandbox: UPDATE_SOURCE_FILE local file.
    Production: raw app.py from UPDATE_SOURCE_URL (your own repo) with an
    optional read-only UPDATE_TOKEN. Unset URL = self-update disabled."""
    if config.update_source_file:
        with open(config.update_source_file, "rb") as f:
            return f.read(), "sandbox-local"
    if not config.update_source_url:
        raise BridgeError(409, "self-update disabled: UPDATE_SOURCE_URL not set")
    headers = {}
    if config.update_token:
        headers["Authorization"] = f"{config.update_auth_scheme} {config.update_token}"
    req = urllib.request.Request(config.update_source_url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read(), resp.headers.get("X-Commit", "update-source")


def install_update(config, source_bytes, commit, db_path=None):
    """Validate, back up current app + DB, atomic swap. Caller exits 75.
    Bad package (syntax/version) rejected before touching current version."""
    try:
        text = source_bytes.decode("utf-8")
        compile(text, "app.py", "exec")
    except (UnicodeDecodeError, SyntaxError) as e:
        raise BridgeError(400, f"bad update package rejected: {e}")
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.M)
    if not m:
        raise BridgeError(400, "bad update package rejected: no VERSION")
    new_version = m.group(1)
    d = app_dir(config)
    os.makedirs(d, exist_ok=True)
    current = os.path.join(d, "app.py")
    meta = read_meta(config)
    if db_path and os.path.isfile(db_path):
        shutil.copy2(db_path, db_path + ".bak")
    if os.path.isfile(current):
        shutil.copy2(current, os.path.join(d, "app.py.prev"))
        meta["prev_commit"] = meta.get("current_commit")
        meta["prev_version"] = meta.get("current_version")
        meta["prev_available"] = True
    tmp = current + ".tmp"
    with open(tmp, "wb") as f:
        f.write(source_bytes); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, current)
    meta["current_commit"] = commit
    meta["current_version"] = new_version
    meta["fail_count"] = 0
    write_meta(config, meta)
    return {"updated_to_version": new_version, "commit": commit,
            "restart": "exit 75, wrapper restarts"}


def manual_rollback(config):
    d = app_dir(config)
    current, prev = os.path.join(d, "app.py"), os.path.join(d, "app.py.prev")
    meta = read_meta(config)
    if not os.path.isfile(prev) or not meta.get("prev_available"):
        raise BridgeError(409, "no previous version available for rollback")
    failed = os.path.join(d, "app.py.failed")
    if os.path.isfile(current):
        os.replace(current, failed)
    os.replace(prev, current)
    meta["current_commit"], meta["prev_commit"] = (
        meta.get("prev_commit"), meta.get("current_commit"))
    meta["current_version"], meta["prev_version"] = (
        meta.get("prev_version"), meta.get("current_version"))
    meta["prev_available"] = False
    meta["fail_count"] = 0
    meta["last_rollback"] = {"at": iso(now_ts()), "automatic": False,
                             "to_version": meta["current_version"]}
    write_meta(config, meta)
    return {"rolled_back_to_version": meta["current_version"],
            "restart": "exit 75, wrapper restarts"}



def dashboard_html(bridge):
    """Read-only dashboard for the owner: tasks + A/B thread conversation."""
    st = bridge.status({})
    tasks = bridge.list_tasks()
    esc = html.escape
    parts = ["""<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="15">
<title>A/B 中間層 Dashboard</title><style>
body{font-family:system-ui,sans-serif;margin:0;background:#111;color:#eee}
header{padding:14px 18px;background:#1c1c22;position:sticky;top:0}
h1{font-size:18px;margin:0} .sub{color:#9aa;font-size:13px;margin-top:4px}
main{padding:14px;max-width:900px;margin:auto}
.task{background:#1c1c22;border:1px solid #333;border-radius:12px;padding:14px;margin-bottom:14px}
.tid{color:#8ab4f8;font-size:12px} .title{font-size:16px;font-weight:600;margin:2px 0}
.badge{display:inline-block;padding:1px 8px;border-radius:99px;font-size:12px;background:#333}
.DONE{background:#14532d}.BLOCKED{background:#7f1d1d}.IN_PROGRESS{background:#1e3a5f}
.ACK_PICKUP{background:#3b2f5f}.DELIVERED{background:#5f4b1e}.WAITING{background:#5f3a1e}
.depwrap{background:#1c1c22;border:1px solid #333;border-radius:12px;padding:14px;margin-bottom:14px}
.deprow{display:flex;flex-wrap:wrap;gap:8px;justify-content:center}
.depcard{flex:1 1 140px;max-width:100%;min-width:0;background:#26262e;border:1px solid #3a3a44;border-radius:10px;padding:9px 10px;text-align:center;word-break:break-word}
.deparrow{text-align:center;color:#9aa;font-size:16px;line-height:1.6}
.waiting{color:#f8b48a;font-size:13px;margin:6px 0}
.meta{color:#9aa;font-size:12px;margin:6px 0}
.msg{margin:8px 0;padding:9px 12px;border-radius:10px;background:#26262e;white-space:pre-wrap;word-break:break-word}
.msg.A{border-left:3px solid #8ab4f8}.msg.B{border-left:3px solid #f8b48a}
.who{font-size:12px;color:#9aa;margin-bottom:3px}
.result{background:#14261a;border-radius:10px;padding:9px 12px;white-space:pre-wrap;margin-top:8px}
</style></head><body><header><h1>Muse A / B 中間層</h1>"""]
    hb = " · ".join(
        f"{a} heartbeat " + ("未有" if v is None else
        f"{v['age_secs']:.0f}s 前" + ("（stale）" if v["stale"] else ""))
        for a, v in st["heartbeats"].items())
    gpu = " · ".join(f"{k}: {v['agent'] if v else '空閒'}" for k, v in st["gpu"].items())
    quota = " · ".join(
        f"Muse {a} 額度 " + ("未報告" if q is None else
        f"每週已用 {q['weekly_used_percent']}% · 額外 {q['extra_remaining']} · 重置 {q['reset_at']}（{q['age_secs']/60:.0f} 分鐘前報告）")
        for a, q in st.get("quota", {}).items())
    unrep = st.get("reporting_unreported", {})
    unrep_line = " · ".join(f"Muse {a} 未交代 {n} 項" for a, n in unrep.items())
    parts.append(f'<div class="sub">v{VERSION} · {esc(hb)}<br>{esc(gpu)}<br>{esc(quota)}<br>{esc(unrep_line)} · 每 15 秒自動刷新</div></header><main>')
    # Dependency graph: unfinished tasks that have dependencies, plus their
    # upstream chain, layered by dependency depth.
    by_id = {t["id"]: t for t in tasks}
    involved = {}
    def _include(task):
        if task["id"] in involved:
            return
        involved[task["id"]] = task
        for dep_id in task["depends_on"]:
            if dep_id in by_id:
                _include(by_id[dep_id])
    for t in tasks:
        if t["status"] != "DONE" and t["depends_on"]:
            _include(t)
    if not involved:
        parts.append('<section class="depwrap"><div class="title">依賴圖</div>'
                     '<div class="meta">冇依賴中任務</div></section>')
    else:
        depth = {}
        def _depth(task_id):
            if task_id not in depth:
                deps = [d for d in by_id[task_id]["depends_on"] if d in involved]
                depth[task_id] = 0 if not deps else 1 + max(_depth(d) for d in deps)
            return depth[task_id]
        layers = {}
        for t in involved.values():
            layers.setdefault(_depth(t["id"]), []).append(t)
        parts.append('<section class="depwrap"><div class="title">依賴圖</div>')
        for i, level in enumerate(sorted(layers)):
            if i:
                parts.append('<div class="deparrow">↓</div>')
            parts.append('<div class="deprow">')
            for t in sorted(layers[level], key=lambda x: x["created_at"]):
                parts.append(
                    f'<div class="depcard"><div class="tid">{esc(t["id"])}</div>'
                    f'<div>{esc(t["title"])}</div>'
                    f'<span class="badge {esc(t["status"])}">{esc(t["status"])}</span>'
                    f'<div class="meta">owner Muse {esc(t["owner"])}</div></div>')
            parts.append('</div>')
        parts.append('</section>')
    for t in reversed(tasks):
        full = bridge.get_task(t["id"])
        parts.append(f'<section class="task"><div class="tid">{esc(t["id"])}</div>'
                     f'<div class="title">{esc(t["title"])}</div>'
                     f'<span class="badge {esc(t["status"])}">{esc(t["status"])}</span> '
                     f'<span class="meta">owner Muse {esc(t["owner"])} · 由 Muse {esc(t["created_by"])} 建立 · {esc(t["created_at"])}'
                     + (f' · 派工 chat：{esc(t["origin_chat_title"])}' if t.get("origin_chat_title") else "")
                     + '</span>')
        if t.get("goal"):
            parts.append(f'<div class="meta">目標：{esc(t["goal"])}</div>')
        if t.get("waiting_on"):
            waiting_titles = "、".join(w["title"] for w in t["waiting_on"])
            parts.append(f'<div class="waiting">等緊：{esc(waiting_titles)}</div>')
        for m in full["messages"]:
            parts.append(f'<div class="msg {esc(m["sender"])}"><div class="who">Muse {esc(m["sender"])} · {esc(m["type"])} · {esc(m["created_at"])}</div>{esc(m["body"])}</div>')
        if t.get("result"):
            parts.append(f'<div class="result">{esc(t["result"])}</div>')
        parts.append("</section>")
    parts.append("</main></body></html>")
    return "".join(parts)


# ---------- HTTP layer ----------
class Handler(BaseHTTPRequestHandler):
    bridge = None
    config = None
    db_path = None
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep message content out of logs
        sys.stderr.write("%s %s\n" % (self.client_address[0], fmt % args))

    def _agent(self):
        return self.config.agent_ips.get(self.client_address[0])

    def _dashboard_allowed(self):
        """Loopback, agent IPs, or DASHBOARD_ALLOWED_CIDRS (your VPN range)."""
        import ipaddress
        try:
            addr = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        if addr.is_loopback:
            return True
        for cidr in self.config.dashboard_cidrs:
            try:
                if addr in ipaddress.ip_network(cidr, strict=False):
                    return True
            except ValueError:
                continue
        return False

    def _send(self, status, obj, content_type="application/json"):
        body = obj if isinstance(obj, bytes) else (
            obj.encode() if isinstance(obj, str)
            else json.dumps(obj, ensure_ascii=False).encode())
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            raise BridgeError(400, "invalid JSON body")

    def _dispatch(self, method):
        path = self.path.split("?")[0]
        query = {}
        if "?" in self.path:
            for pair in self.path.split("?", 1)[1].split("&"):
                if "=" in pair:
                    k, v = pair.split("=", 1); query[k] = v
        if path == "/healthz":
            return self._send(200, {"health": "ok", "version": VERSION})
        if method == "GET" and path in ("/dashboard", "/"):
            if self._agent() is None and not self._dashboard_allowed():
                raise BridgeError(403, "dashboard source not allowed")
            return self._send(200, dashboard_html(self.bridge),
                              "text/html; charset=utf-8")
        agent = self._agent()
        if agent is None:
            raise BridgeError(403, "source IP not in allowlist")
        b = self.bridge
        m = re.match(r"^/api/tasks/([^/]+)(?:/(pickup|start|done|block|messages|origin|decision|archive\.md))?$", path)
        if method == "GET" and path == "/api/status":
            return self._send(200, b.status(read_meta(self.config)))
        if method == "GET" and path == "/api/pending":
            return self._send(200, b.pending_for(agent))
        if method == "GET" and path == "/api/reporting":
            want = query.get("for", agent)
            if want != agent:
                raise BridgeError(403, "reporting queue is per-agent")
            return self._send(200, b.reporting_queue(agent))
        if method == "POST" and path == "/api/reporting/mark":
            return self._send(200, b.reporting_mark(
                agent, self._body().get("message_ids")))
        if method == "POST" and path == "/api/quota":
            return self._send(200, b.report_quota(agent, self._body()))
        if method == "POST" and path == "/api/heartbeat":
            return self._send(200, b.heartbeat(agent, self._body().get("detail", "")))
        if method == "POST" and path == "/api/tasks":
            return self._send(201, b.create_task(agent, self._body()))
        if method == "GET" and path == "/api/tasks":
            return self._send(200, {"tasks": b.list_tasks(
                query.get("status"), query.get("owner"))})
        if m:
            task_id, action = m.group(1), m.group(2)
            if method == "GET" and action is None:
                return self._send(200, b.get_task(task_id))
            if method == "GET" and action == "archive.md":
                return self._send(200, b.archive_markdown(task_id),
                                  "text/markdown; charset=utf-8")
            if method == "POST" and action in ("pickup", "start", "done", "block"):
                return self._send(200, b.transition(agent, task_id, action, self._body()))
            if method == "POST" and action == "origin":
                return self._send(200, b.set_origin(agent, task_id, self._body()))
            if method == "POST" and action == "messages":
                data = self._body()
                return self._send(201, b.post_message(
                    agent, task_id, data.get("type", ""), data.get("body", ""),
                    data.get("options")))
            if method == "POST" and action == "decision":
                return self._send(200, b.decide(
                    agent, task_id, self._body().get("choice")))
        if method == "GET" and path == "/api/gpu":
            return self._send(200, b.gpu_status())
        if method == "POST" and path == "/api/gpu/acquire":
            data = self._body()
            return self._send(200, b.gpu_acquire(
                agent, data.get("resources", []), data.get("purpose", ""),
                data.get("ttl_secs", 3600)))
        if method == "POST" and path == "/api/gpu/release":
            return self._send(200, b.gpu_release(
                agent, self._body().get("resources", [])))
        dm = re.match(r"^/api/admin/tasks/([^/]+)$", path)
        if method == "DELETE" and dm:
            if agent != "A":
                raise BridgeError(403, "delete only agent A can trigger")
            return self._send(200, b.delete_task(agent, dm.group(1)))
        if method == "POST" and path in ("/api/admin/update", "/api/admin/rollback"):
            if agent != "A":
                raise BridgeError(403, "update/rollback only agent A can trigger")
            if path.endswith("update"):
                source, commit = fetch_update_source(self.config)
                result = install_update(self.config, source, commit, self.db_path)
            else:
                result = manual_rollback(self.config)
            self._send(200, result)
            threading.Timer(0.5, lambda: os._exit(RESTART_EXIT_CODE)).start()
            return
        raise BridgeError(404, f"no route {method} {path}")

    def do_GET(self):
        try:
            self._dispatch("GET")
        except BridgeError as e:
            self._send(e.status, {"error": e.message})

    def do_POST(self):
        try:
            self._dispatch("POST")
        except BridgeError as e:
            self._send(e.status, {"error": e.message})

    def do_DELETE(self):
        try:
            self._dispatch("DELETE")
        except BridgeError as e:
            self._send(e.status, {"error": e.message})


def watchdog_loop(bridge, interval=30):
    while True:
        time.sleep(interval)
        try:
            bridge.run_watchdog()
        except Exception as e:  # watchdog must not die silently
            print(f"[watchdog] error: {e}", flush=True)


def main():
    config = Config()
    if not config.agent_ips:
        raise SystemExit("AGENT_A_IP / AGENT_B_IP not set: refusing to start "
                         "with empty allowlist (fail closed)")
    os.makedirs(config.data_dir, exist_ok=True)
    db_path = os.path.join(config.data_dir, "bridge.db")
    Handler.bridge = Bridge(db_path, config)
    Handler.config = config
    Handler.db_path = db_path
    threading.Thread(target=watchdog_loop, args=(Handler.bridge,),
                     daemon=True).start()
    server = ThreadingHTTPServer((config.bind_host, config.port), Handler)
    print(f"multi-muse-task-dispatcher middleware v{VERSION} on {config.bind_host}:{config.port} "
          f"agents={sorted(config.agent_ips.values())}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
