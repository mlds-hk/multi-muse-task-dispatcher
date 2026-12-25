#!/usr/bin/env python3
"""啟動 wrapper（self-update 監督）。

優先行 data volume /data/app/app.py（self-update 換入），冇先行 image
內置 /app/app.py。啟動後短時間連續退出 MAX_FAILS 次 → 自動退回
app.py.prev，冇 prev 就退回內置版，壞版保留 app.py.failed。
Exit code 75 = app 主動要求 restart（更新/手動 rollback），唔計失敗。
"""
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

RESTART_EXIT_CODE = 75
DATA_DIR = os.environ.get("DATA_DIR", "/data")
APP_DIR = os.environ.get("AGENT_BRIDGE_APP_DIR", os.path.join(DATA_DIR, "app"))
BAKED_APP = os.environ.get("AGENT_BRIDGE_BAKED_APP", "/app/app.py")
STABLE_SECS = float(os.environ.get("WRAPPER_STABLE_SECS", "30"))
MAX_FAILS = int(os.environ.get("WRAPPER_MAX_FAILS", "3"))
RESTART_DELAY = float(os.environ.get("WRAPPER_RESTART_DELAY", "2"))
META_PATH = os.path.join(APP_DIR, "meta.json")
CURRENT_APP = os.path.join(APP_DIR, "app.py")
PREV_APP = os.path.join(APP_DIR, "app.py.prev")
FAILED_APP = os.path.join(APP_DIR, "app.py.failed")
_child = None


def log(msg):
    print(f"[wrapper] {msg}", flush=True)


def read_meta():
    try:
        with open(META_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_meta(meta):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = META_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, META_PATH)


def do_rollback(meta, reason):
    failed_commit, failed_version = meta.get("current_commit"), meta.get("current_version")
    if os.path.isfile(PREV_APP):
        os.replace(CURRENT_APP, FAILED_APP)
        os.replace(PREV_APP, CURRENT_APP)
        meta["current_commit"] = meta.get("prev_commit")
        meta["current_version"] = meta.get("prev_version")
        where = "prev"
    elif os.path.isfile(CURRENT_APP):
        os.replace(CURRENT_APP, FAILED_APP)
        meta["current_commit"] = meta["current_version"] = None
        where = "baked"
    else:
        return None
    meta["prev_commit"], meta["prev_version"] = failed_commit, failed_version
    meta["prev_available"] = False
    meta["fail_count"] = 0
    meta["last_rollback"] = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "reason": reason, "automatic": True,
        "from_version": failed_version, "to_version": meta["current_version"],
        "to": where}
    write_meta(meta)
    log(f"crash-loop rollback to {where} (failed version={failed_version})")
    return where


_stopping = False


def main():
    global _child

    def forward(signum, _frame):
        global _stopping
        _stopping = True
        if _child and _child.poll() is None:
            _child.send_signal(signum)
    signal.signal(signal.SIGTERM, forward)
    signal.signal(signal.SIGINT, forward)

    while True:
        target = CURRENT_APP if os.path.isfile(CURRENT_APP) else BAKED_APP
        started = time.time()
        _child = subprocess.Popen([sys.executable, target])
        rc = _child.wait()
        if _stopping:
            log("stopping on signal")
            return
        duration = time.time() - started
        if rc == RESTART_EXIT_CODE:
            log("app requested restart (update/rollback)")
            continue
        meta = read_meta()
        if duration >= STABLE_SECS:
            meta["fail_count"] = 0
            write_meta(meta)
            log(f"app exited rc={rc} after {duration:.0f}s stable; restarting")
        else:
            meta["fail_count"] = int(meta.get("fail_count", 0)) + 1
            write_meta(meta)
            log(f"app exited rc={rc} after {duration:.1f}s "
                f"(fail {meta['fail_count']}/{MAX_FAILS})")
            if meta["fail_count"] >= MAX_FAILS and target == CURRENT_APP:
                do_rollback(meta, "crash-loop")
        time.sleep(RESTART_DELAY)


if __name__ == "__main__":
    main()
