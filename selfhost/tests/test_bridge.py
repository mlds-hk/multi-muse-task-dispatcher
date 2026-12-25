#!/usr/bin/env python3
"""Sandbox tests for the SelfHost middleware. Run: python3 -m unittest discover tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app as bridge_app
from app import Bridge, BridgeError, Config, Handler
from http.server import ThreadingHTTPServer


def make_config(tmp, **over):
    env = {"DATA_DIR": tmp, "AGENT_A_IP": "127.0.0.1",
           "AGENT_B_IP": "127.0.0.2", "MAX_QA_ROUNDS": "3",
           "PICKUP_TIMEOUT_SECS": "900", "PROGRESS_TIMEOUT_SECS": "3600"}
    env.update(over)
    return Config(env)


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.clock = [1_700_000_000.0]
        self.cfg = make_config(self.tmp)
        self.b = Bridge(os.path.join(self.tmp, "bridge.db"), self.cfg,
                        clock=lambda: self.clock[0])

    def task(self, title=None):
        self._n = getattr(self, "_n", 0) + 1
        return self.b.create_task("A", {"title": title or f"loop test {self._n}",
                                        "owner": "B", "goal": "prove it"})

    def test_full_loop_create_pickup_thread_done(self):
        t = self.task()
        self.assertEqual(t["status"], "DELIVERED")
        self.assertRegex(t["id"], r"TASK-\d{8}-001")
        pending = self.b.pending_for("B")
        self.assertEqual([p["id"] for p in pending["pending"]], [t["id"]])
        self.assertEqual(self.b.transition("B", t["id"], "pickup")["status"],
                         "ACK_PICKUP")
        self.assertEqual(self.b.transition("B", t["id"], "start")["status"],
                         "IN_PROGRESS")
        self.b.post_message("B", t["id"], "question", "用邊個 model?")
        self.b.post_message("A", t["id"], "answer", "Qwen4")
        done = self.b.transition("B", t["id"], "done", {"result": "ok"})
        self.assertEqual(done["status"], "DONE")
        archive = self.b.archive_markdown(t["id"])
        self.assertIn("用邊個 model?", archive)
        self.assertIn("prove it", archive)

    def test_transition_guards(self):
        t = self.task()
        with self.assertRaises(BridgeError):  # A cannot pickup B's task
            self.b.transition("A", t["id"], "pickup")
        with self.assertRaises(BridgeError):  # cannot start before pickup
            self.b.transition("B", t["id"], "start")
        with self.assertRaises(BridgeError):
            self.b.transition("B", "TASK-00000000-999", "pickup")

    def test_qa_limit_blocks_and_decision_unblocks(self):
        t = self.task()
        self.b.transition("B", t["id"], "pickup")
        self.b.transition("B", t["id"], "start")
        for i in range(3):
            r = self.b.post_message("B", t["id"], "question", f"q{i}")
            self.assertIsNone(r["escalated"])
            self.b.post_message("A", t["id"], "answer", f"a{i}")
        r = self.b.post_message("B", t["id"], "question", "q4 over limit")
        self.assertEqual(r["escalated"], "QA_LIMIT")
        self.assertEqual(r["task_status"], "BLOCKED")
        self.assertEqual(self.b.pending_for("A")["blocked_escalations"][0]["id"],
                         t["id"])
        r = self.b.post_message("A", t["id"], "decision", "Owner decision: go with option A")
        self.assertEqual(r["task_status"], "IN_PROGRESS")

    def test_decision_request_blocks(self):
        t = self.task()
        r = self.b.post_message("B", t["id"], "decision_request", "A 定 B?")
        self.assertEqual((r["escalated"], r["task_status"]),
                         ("DECISION_NEEDED", "BLOCKED"))

    def test_watchdog_pickup_and_progress_timeout(self):
        t1 = self.task()
        self.clock[0] += 901
        actions = self.b.run_watchdog()
        self.assertIn({"task": t1["id"], "action": "TIMEOUT_PICKUP"}, actions)
        self.assertEqual(self.b.get_task(t1["id"])["blocked_reason"],
                         "TIMEOUT_PICKUP")
        t2 = self.task()
        self.b.transition("B", t2["id"], "pickup")
        self.b.transition("B", t2["id"], "start")
        self.clock[0] += 3601
        actions = self.b.run_watchdog()
        self.assertIn({"task": t2["id"], "action": "TIMEOUT_PROGRESS"}, actions)

    def test_gpu_lock_conflict_release_expiry(self):
        self.b.gpu_acquire("A", ["GPU0"], "comfyui batch", 3600)
        with self.assertRaises(BridgeError) as cm:
            self.b.gpu_acquire("B", ["GPU0"], "gen image", 3600)
        self.assertEqual(cm.exception.status, 409)
        self.b.gpu_acquire("B", ["GPU1"], "gen image", 60)
        with self.assertRaises(BridgeError):  # B cannot release A's lock
            self.b.gpu_release("B", ["GPU0"])
        self.b.gpu_release("A", ["GPU0"])
        self.b.gpu_acquire("B", ["GPU0"], "now mine", 3600)
        self.clock[0] += 61
        actions = self.b.run_watchdog()
        self.assertIn({"gpu": "GPU1", "action": "LOCK_EXPIRED"}, actions)
        self.assertIsNone(self.b.gpu_status()["GPU1"])

    def test_heartbeat_and_status(self):
        self.b.heartbeat("A", "checker")
        st = self.b.status({"current_commit": "abc123"})
        self.assertEqual(st["commit"], "abc123")
        self.assertFalse(st["heartbeats"]["A"]["stale"])
        self.assertIsNone(st["heartbeats"]["B"])
        self.clock[0] += 241
        self.assertTrue(self.b.status()["heartbeats"]["A"]["stale"])


    def test_anti_loop_limits(self):
        t = self.task("dup title")
        with self.assertRaises(BridgeError):  # duplicate active title+owner
            self.task("dup title")
        for i in range(5):
            self.b.post_message("B", t["id"], "info", f"n{i}")
        # shrink limit via config then next info blocks
        self.cfg.max_messages_per_task = 5
        with self.assertRaises(BridgeError):
            self.b.post_message("B", t["id"], "info", "too many")
        self.assertEqual(self.b.get_task(t["id"])["status"], "BLOCKED")
        # daily creation cap
        self.cfg.max_tasks_per_day = 1
        with self.assertRaises(BridgeError):
            self.b.create_task("A", {"title": "another", "owner": "B"})


    def test_dashboard_renders_conversation(self):
        t = self.task("dash title")
        self.b.post_message("B", t["id"], "question", "用邊個 model?")
        page = bridge_app.dashboard_html(self.b)
        self.assertIn("dash title", page)
        self.assertIn("用邊個 model?", page)
        self.assertIn("Muse B", page)
        self.b.gpu_acquire("B", ["GPU0"], "test", 3600)
        page = bridge_app.dashboard_html(self.b)
        self.assertIn("GPU0: B", page)
        self.b.report_quota("B", {"weekly_used_percent": 3,
            "extra_used_percent": 0, "extra_remaining": "1B",
            "reset_at": "2026-12-26 23:05 HKT"})
        page = bridge_app.dashboard_html(self.b)
        self.assertIn("Muse B 額度", page)
        self.assertIn("每週已用 3", page)


class SelfUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = make_config(self.tmp)
        os.makedirs(os.path.join(self.tmp, "app"))
        with open(os.path.join(self.tmp, "app", "app.py"), "w") as f:
            f.write('VERSION = "0.1.0"\n')
        bridge_app.write_meta(self.cfg, {"current_version": "0.1.0",
                                         "current_commit": "old"})

    def test_good_update_swaps_and_backs_up(self):
        db = os.path.join(self.tmp, "bridge.db")
        open(db, "w").write("db")
        result = bridge_app.install_update(
            self.cfg, b'VERSION = "0.2.0"\nprint("hi")\n', "newcommit", db)
        self.assertEqual(result["updated_to_version"], "0.2.0")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "app", "app.py.prev")))
        self.assertTrue(os.path.isfile(db + ".bak"))
        meta = bridge_app.read_meta(self.cfg)
        self.assertEqual((meta["current_version"], meta["prev_version"]),
                         ("0.2.0", "0.1.0"))

    def test_bad_package_rejected_current_untouched(self):
        with self.assertRaises(BridgeError):
            bridge_app.install_update(self.cfg, b"def broken(:\n", "bad")
        with self.assertRaises(BridgeError):
            bridge_app.install_update(self.cfg, b"print('no version')\n", "bad")
        with open(os.path.join(self.tmp, "app", "app.py")) as f:
            self.assertIn("0.1.0", f.read())

    def test_manual_rollback(self):
        bridge_app.install_update(self.cfg, b'VERSION = "0.2.0"\n', "c2")
        result = bridge_app.manual_rollback(self.cfg)
        self.assertEqual(result["rolled_back_to_version"], "0.1.0")
        with open(os.path.join(self.tmp, "app", "app.py")) as f:
            self.assertIn("0.1.0", f.read())

    def test_wrapper_crash_loop_rollback(self):
        # current = crash-looping bad app, prev = good app that exits 75 once
        app_dir = os.path.join(self.tmp, "app")
        with open(os.path.join(app_dir, "app.py"), "w") as f:
            f.write("raise SystemExit(1)\n")
        marker = os.path.join(self.tmp, "prev-ran")
        with open(os.path.join(app_dir, "app.py.prev"), "w") as f:
            f.write(f"open({marker!r},'w').write('ran')\n"
                    "import time; time.sleep(30)\n")
        bridge_app.write_meta(self.cfg, {"current_version": "bad",
                                         "prev_version": "good",
                                         "prev_available": True})
        env = {**os.environ, "DATA_DIR": self.tmp,
               "WRAPPER_STABLE_SECS": "5", "WRAPPER_MAX_FAILS": "3",
               "WRAPPER_RESTART_DELAY": "0.1"}
        proc = subprocess.Popen(
            [sys.executable,
             os.path.join(os.path.dirname(__file__), "..", "wrapper.py")],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.time() + 20
            while time.time() < deadline and not os.path.isfile(marker):
                time.sleep(0.2)
            self.assertTrue(os.path.isfile(marker),
                            "wrapper did not roll back to prev version")
            meta = bridge_app.read_meta(self.cfg)
            self.assertTrue(meta["last_rollback"]["automatic"])
            self.assertEqual(meta["current_version"], "good")
        finally:
            proc.terminate()
            proc.wait(timeout=5)


class HttpTest(unittest.TestCase):
    def serve(self, cfg):
        Handler.bridge = Bridge(os.path.join(cfg.data_dir, "bridge.db"), cfg)
        Handler.config = cfg
        Handler.db_path = os.path.join(cfg.data_dir, "bridge.db")
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, server.server_address[1]

    def req(self, port, method, path, data=None):
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{path}", method=method,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_http_loop_and_allowlist(self):
        tmp = tempfile.mkdtemp()
        server, port = self.serve(make_config(tmp))
        try:
            status, task = self.req(port, "POST", "/api/tasks",
                                    {"title": "http task", "owner": "B"})
            self.assertEqual(status, 201)
            status, st = self.req(port, "GET", "/api/status")
            self.assertEqual((status, st["health"]), (200, "ok"))
            status, pending = self.req(port, "GET", "/api/pending")
            self.assertEqual(status, 200)  # A: no pending, heartbeat recorded
        finally:
            server.shutdown()
        # allowlist: A/B IPs are not 127.0.0.1 → 403, healthz still open
        tmp2 = tempfile.mkdtemp()
        cfg = make_config(tmp2, AGENT_A_IP="192.0.2.10", AGENT_B_IP="")
        server, port = self.serve(cfg)
        try:
            status, _ = self.req(port, "GET", "/api/status")
            self.assertEqual(status, 403)
            status, body = self.req(port, "GET", "/healthz")
            self.assertEqual(status, 200)
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()


class ReportingTest(CoreTest):
    def test_origin_recorded_and_queue_flow(self):
        t = self.b.create_task("A", {"title": "origin task", "owner": "B",
            "origin_chat_id": "chat-123", "origin_chat_title": "project chat"})
        self.assertEqual(t["origin_chat_id"], "chat-123")
        self.assertEqual(t["origin_chat_title"], "project chat")
        self.assertEqual(self.b.reporting_queue("A")["unreported_count"], 0)
        self.b.transition("B", t["id"], "pickup")   # status msg 入隊
        self.b.transition("B", t["id"], "start")
        self.b.post_message("B", t["id"], "question", "點做?")
        self.b.post_message("A", t["id"], "answer", "照 spec")  # A answer 入隊
        q = self.b.reporting_queue("A")
        self.assertEqual(q["unreported_count"], 4)
        self.assertEqual(q["items"][0]["origin_chat_id"], "chat-123")
        self.assertIn("pickup", q["items"][0]["body"])
        # B 唔可以睇/標 A 嘅隊列（B 無派工，隊列空；mark 唔到 A 嘅）
        self.assertEqual(self.b.reporting_queue("B")["unreported_count"], 0)
        r = self.b.reporting_mark("B", [i["seq"] for i in q["items"]])
        self.assertEqual(r["marked"], 0)
        r = self.b.reporting_mark("A", [i["seq"] for i in q["items"][:2]])
        self.assertEqual((r["marked"], r["remaining"]), (2, 2))
        self.b.transition("B", t["id"], "done", {"result": "搞掂"})
        q = self.b.reporting_queue("A")
        self.assertEqual(q["unreported_count"], 3)
        self.assertIn("已完成", q["items"][-1]["body"])
        self.b.reporting_mark("A", [i["seq"] for i in q["items"]])
        self.assertEqual(self.b.reporting_queue("A")["unreported_count"], 0)
        # decision 預標已交代
        t2 = self.b.create_task("A", {"title": "decision task", "owner": "B"})
        self.b.post_message("B", t2["id"], "decision_request", "A 定 B?")
        self.b.post_message("A", t2["id"], "decision", "Owner chose A")
        types = [i["type"] for i in self.b.reporting_queue("A")["items"]]
        self.assertEqual(types, ["decision_request"])

    def test_set_origin_backfill_and_permission(self):
        t = self.task()
        r = self.b.set_origin("A", t["id"], {"origin_chat_id": "c1",
                                             "origin_chat_title": "舊任務"})
        self.assertEqual(r["origin_chat_title"], "舊任務")
        with self.assertRaises(BridgeError):  # B 非 creator 又非 A
            self.b.set_origin("B", t["id"], {"origin_chat_id": "x"})

    def test_migration_old_db(self):
        import sqlite3 as sq
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "bridge.db")
        db = sq.connect(path)
        db.executescript("""
        CREATE TABLE tasks(id TEXT PRIMARY KEY, title TEXT NOT NULL,
          owner TEXT NOT NULL, created_by TEXT NOT NULL,
          background TEXT DEFAULT '', goal TEXT DEFAULT '',
          boundaries TEXT DEFAULT '', deliverables TEXT DEFAULT '',
          criteria TEXT DEFAULT '', status TEXT NOT NULL,
          blocked_reason TEXT DEFAULT '', qa_rounds INTEGER NOT NULL DEFAULT 0,
          result TEXT DEFAULT '', created_at REAL NOT NULL,
          updated_at REAL NOT NULL, pickup_at REAL, started_at REAL,
          done_at REAL);
        CREATE TABLE messages(seq INTEGER PRIMARY KEY AUTOINCREMENT,
          task_id TEXT NOT NULL, sender TEXT NOT NULL, type TEXT NOT NULL,
          body TEXT NOT NULL, created_at REAL NOT NULL);
        INSERT INTO tasks VALUES('TASK-OLD-001','old done','B','A','','','','',
          '','DONE','',0,'',1,1,1,1,1);
        INSERT INTO tasks VALUES('TASK-OLD-002','old active','B','A','','','','',
          '','IN_PROGRESS','',0,'',1,1,1,1,NULL);
        INSERT INTO messages(task_id,sender,type,body,created_at)
          VALUES('TASK-OLD-001','B','info','done milestone',2);
        INSERT INTO messages(task_id,sender,type,body,created_at)
          VALUES('TASK-OLD-002','B','info','active milestone',2);
        """)
        db.commit(); db.close()
        b = Bridge(path, make_config(tmp), clock=lambda: self.clock[0])
        q = b.reporting_queue("A")
        self.assertEqual(q["unreported_count"], 1)  # 只 active 嗰條
        self.assertEqual(q["items"][0]["body"], "active milestone")
        self.assertEqual(b.get_task("TASK-OLD-002")["origin_chat_id"], "")
        # 再開一次唔重複 migration / 唔重置 flag
        b.reporting_mark("A", [q["items"][0]["seq"]])
        b2 = Bridge(path, make_config(tmp), clock=lambda: self.clock[0])
        self.assertEqual(b2.reporting_queue("A")["unreported_count"], 0)


class DependencyTest(CoreTest):
    def dep_task(self, title, deps, owner="B"):
        return self.b.create_task("A", {"title": title, "owner": owner,
                                        "depends_on": deps})

    def finish(self, task_id, owner="B"):
        self.b.transition(owner, task_id, "pickup")
        self.b.transition(owner, task_id, "start")
        return self.b.transition(owner, task_id, "done", {"result": "ok"})

    def test_chain_waits_pending_excludes_and_pickup_rejected(self):
        up = self.task("upstream")
        down = self.dep_task("downstream", [up["id"]])
        self.assertEqual(down["status"], "WAITING")
        self.assertEqual(down["depends_on"], [up["id"]])
        self.assertEqual(down["waiting_on"],
                         [{"id": up["id"], "title": "upstream",
                           "status": "DELIVERED"}])
        self.assertIsNone(down["delivered_at"])
        pending_ids = [p["id"] for p in self.b.pending_for("B")["pending"]]
        self.assertEqual(pending_ids, [up["id"]])
        with self.assertRaises(BridgeError) as cm:
            self.b.transition("B", down["id"], "pickup")
        self.assertEqual(cm.exception.status, 409)

    def test_upstream_done_releases_once(self):
        up = self.task("up release")
        down = self.dep_task("down release", [up["id"]])
        self.finish(up["id"])
        got = self.b.get_task(down["id"])
        self.assertEqual(got["status"], "DELIVERED")
        self.assertIsNotNone(got["delivered_at"])
        self.assertEqual(got["waiting_on"], [])
        self.assertIn(down["id"],
                      [p["id"] for p in self.b.pending_for("B")["pending"]])
        releases = [m for m in got["messages"]
                    if "依賴完成，已放行接工" in m["body"]]
        self.assertEqual(len(releases), 1)
        # 放行訊息入 reporting 隊列
        bodies = [i["body"] for i in self.b.reporting_queue("A")["items"]]
        self.assertTrue(any("依賴完成，已放行接工" in b for b in bodies))

    def test_multi_dep_partial_done_stays_waiting(self):
        up1 = self.task("up one")
        up2 = self.task("up two")
        down = self.dep_task("down both", [up1["id"], up2["id"], up1["id"]])
        self.assertEqual(down["depends_on"], [up1["id"], up2["id"]])  # 去重
        self.finish(up1["id"])
        got = self.b.get_task(down["id"])
        self.assertEqual(got["status"], "WAITING")
        self.assertEqual([w["id"] for w in got["waiting_on"]], [up2["id"]])
        self.finish(up2["id"])
        self.assertEqual(self.b.get_task(down["id"])["status"], "DELIVERED")

    def test_invalid_depends_on_400(self):
        with self.assertRaises(BridgeError) as cm:
            self.dep_task("bad dep", ["TASK-00000000-999"])
        self.assertEqual(cm.exception.status, 400)
        with self.assertRaises(BridgeError) as cm:
            self.b.create_task("A", {"title": "not list", "owner": "B",
                                     "depends_on": "TASK-1"})
        self.assertEqual(cm.exception.status, 400)
        self.cfg.max_tasks_per_day = 100
        ups = [self.task(f"many {i}")["id"] for i in range(21)]
        with self.assertRaises(BridgeError) as cm:
            self.dep_task("too many", ups)
        self.assertEqual(cm.exception.status, 400)

    def test_dep_already_done_delivers_immediately(self):
        up = self.task("already done up")
        self.finish(up["id"])
        down = self.dep_task("down immediate", [up["id"]])
        self.assertEqual(down["status"], "DELIVERED")
        self.assertIsNotNone(down["delivered_at"])
        self.assertEqual(down["waiting_on"], [])

    def test_watchdog_never_blocks_waiting_and_uses_delivered_at(self):
        up = self.task("slow upstream")
        down = self.dep_task("patient downstream", [up["id"]])
        self.clock[0] += 5000  # 遠超 pickup timeout
        self.b.run_watchdog()
        self.assertEqual(self.b.get_task(down["id"])["status"], "WAITING")
        # 上游俾 watchdog BLOCKED，decision 解封返 DELIVERED，之後完成放行
        self.assertEqual(self.b.get_task(up["id"])["status"], "BLOCKED")
        self.b.post_message("A", up["id"], "decision", "Owner: proceed")
        self.assertEqual(self.b.get_task(up["id"])["status"], "DELIVERED")
        self.finish(up["id"])
        self.assertEqual(self.b.get_task(down["id"])["status"], "DELIVERED")
        # 放行後 pickup timeout 由 delivered_at 計，唔係 created_at
        self.clock[0] += 800
        self.b.run_watchdog()
        self.assertEqual(self.b.get_task(down["id"])["status"], "DELIVERED")
        self.clock[0] += 200
        self.b.run_watchdog()
        got = self.b.get_task(down["id"])
        self.assertEqual((got["status"], got["blocked_reason"]),
                         ("BLOCKED", "TIMEOUT_PICKUP"))

    def test_decision_unblock_returns_to_waiting(self):
        up = self.task("block up")
        down = self.dep_task("block down", [up["id"]])
        blocked = self.b.transition("A", down["id"], "block",
                                    {"reason": "DECISION_NEEDED"})
        self.assertEqual(blocked["status"], "BLOCKED")
        r = self.b.post_message("A", down["id"], "decision", "Owner decision")
        self.assertEqual(r["task_status"], "WAITING")
        self.finish(up["id"])
        self.assertEqual(self.b.get_task(down["id"])["status"], "DELIVERED")

    def test_dashboard_dependency_graph(self):
        page = bridge_app.dashboard_html(self.b)
        self.assertIn("冇依賴中任務", page)
        up = self.task("graph upstream")
        down = self.dep_task("graph downstream", [up["id"]])
        page = bridge_app.dashboard_html(self.b)
        self.assertIn("依賴圖", page)
        self.assertIn("graph upstream", page)
        self.assertIn("graph downstream", page)
        self.assertIn("WAITING", page)
        self.assertIn("等緊：graph upstream", page)
        self.assertIn("↓", page)


class DeleteTaskTest(CoreTest):
    def test_a_delete_removes_task_messages_and_deps(self):
        up = self.task("delete upstream")
        down = self.b.create_task("A", {"title": "delete downstream",
                                        "owner": "B",
                                        "depends_on": [up["id"]]})
        self.b.post_message("B", up["id"], "info", "note")
        r = self.b.delete_task("A", up["id"])
        self.assertEqual(r["deleted"], up["id"])
        self.assertGreaterEqual(r["messages_deleted"], 1)
        self.assertEqual(r["deps_deleted"], 1)
        with self.assertRaises(BridgeError) as cm:
            self.b.get_task(up["id"])
        self.assertEqual(cm.exception.status, 404)
        kept = self.b.get_task(down["id"])
        self.assertEqual(kept["depends_on"], [])

    def test_delete_missing_404(self):
        with self.assertRaises(BridgeError) as cm:
            self.b.delete_task("A", "TASK-00000000-999")
        self.assertEqual(cm.exception.status, 404)

    def test_b_delete_403_task_unchanged(self):
        t = self.task("keep me")
        with self.assertRaises(BridgeError) as cm:
            self.b.delete_task("B", t["id"])
        self.assertEqual(cm.exception.status, 403)
        self.assertEqual(self.b.get_task(t["id"])["status"], "DELIVERED")


class DecisionButtonTest(CoreTest):
    def blocked_with_options(self):
        t = self.task("decide me")
        self.b.transition("B", t["id"], "pickup")
        self.b.transition("B", t["id"], "start")
        self.b.post_message("B", t["id"], "decision_request",
                            "先修邊個？", options=["A 先修顯示", "B 先修效能",
                                               "A+B 一齊修"])
        return t

    def test_options_exposed_only_while_blocked(self):
        t = self.blocked_with_options()
        got = self.b.get_task(t["id"])
        self.assertEqual(got["status"], "BLOCKED")
        self.assertEqual(got["decision_options"],
                         ["A 先修顯示", "B 先修效能", "A+B 一齊修"])
        msgs = [m for m in got["messages"]
                if m["type"] == "decision_request"]
        self.assertEqual(msgs[0]["options"], got["decision_options"])

    def test_decide_unblocks_and_enters_reporting(self):
        t = self.blocked_with_options()
        r = self.b.decide("A", t["id"], "A+B 一齊修")
        self.assertEqual(r["task_status"], "IN_PROGRESS")
        self.assertEqual(r["decision_options"], [])
        got = self.b.get_task(t["id"])
        dec = [m for m in got["messages"] if m["type"] == "decision"]
        self.assertEqual(len(dec), 1)
        self.assertIn("Owner decided via Dashboard: A+B 一齊修",
                      dec[0]["body"])
        queue = self.b.reporting_queue("A")["items"]
        self.assertIn(dec[0]["seq"], [i["seq"] for i in queue])

    def test_decide_rejects_unknown_choice_and_non_blocked(self):
        t = self.blocked_with_options()
        with self.assertRaises(BridgeError) as cm:
            self.b.decide("A", t["id"], "C 唔做")
        self.assertEqual(cm.exception.status, 400)
        self.b.decide("A", t["id"], "A 先修顯示")
        with self.assertRaises(BridgeError) as cm:
            self.b.decide("A", t["id"], "A 先修顯示")
        self.assertEqual(cm.exception.status, 409)

    def test_options_validation(self):
        t = self.task("validate options")
        for bad in (["only one"], ["a", "a"], ["a", ""], "notalist",
                    [str(i) for i in range(7)]):
            with self.assertRaises(BridgeError):
                self.b.post_message("B", t["id"], "decision_request",
                                    "q?", options=bad)
        with self.assertRaises(BridgeError):
            self.b.post_message("B", t["id"], "question", "q?",
                                options=["a", "b"])
