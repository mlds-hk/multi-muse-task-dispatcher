#!/usr/bin/env python3
"""Zero-token checker for Multi-Muse Task Dispatcher (SelfHost edition).

Polls the middleware every POLL_SECS (default 30) and runs WAKE_COMMAND
only when something NEW appears for this agent:
  - a task delivered to this agent (pending)
  - a BLOCKED escalation (agent A sees all blocked tasks)
  - an unreported reporting-queue item (milestone/question/completion
    on a task this agent dispatched)

The checker itself is plain code: it burns no assistant quota while idle.
Waking the assistant is platform-specific, so it is YOUR command: set
WAKE_COMMAND to whatever wakes your assistant (a scheduled-job trigger,
a webhook call, a message send...). The new-items summary is passed as
JSON on stdin and in the CHECKER_EVENT environment variable.

Identity: the middleware identifies agents by source IP, so this script
must run from the machine/VM whose IP is AGENT_A_IP or AGENT_B_IP.
AGENT_ID here only labels state/events; it is not authentication.

Config (env or flags; flags win):
  BRIDGE_URL   middleware base URL   (default http://127.0.0.1:8790)
  AGENT_ID     "A" or "B"            (required)
  WAKE_COMMAND shell command to run on new items (required unless --dry-run)
  STATE_FILE   dedupe state path     (default ~/.multi-muse-checker-state.json)
  POLL_SECS    poll interval         (default 30)

Usage:
  checker.py                 # loop forever
  checker.py --once          # single poll (e.g. from cron/systemd timer)
  checker.py --once --dry-run  # print what would wake, run nothing,
                               # and do not advance state
  checker.py --baseline      # mark current items seen without waking

Pair with a slow platform-scheduler fallback (e.g. every 900s) for when
this machine/VM is asleep: the 30/0/900 pattern. See docs/SELFHOST.md.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request


def fetch_json(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def collect(bridge_url):
    """Current wake-worthy item keys + summaries from the middleware."""
    pending = fetch_json(bridge_url + "/api/pending")
    reporting = fetch_json(bridge_url + "/api/reporting")
    items = {}
    for t in pending.get("pending", []):
        items[f"pending:{t['id']}"] = {
            "kind": "pending", "task_id": t["id"], "title": t.get("title", "")}
    for t in pending.get("blocked_escalations", []):
        items[f"blocked:{t['id']}:{t.get('blocked_reason', '')}"] = {
            "kind": "blocked", "task_id": t["id"], "title": t.get("title", ""),
            "blocked_reason": t.get("blocked_reason", "")}
    for m in reporting.get("items", []):
        items[f"report:{m['seq']}"] = {
            "kind": "report", "task_id": m["task_id"], "seq": m["seq"],
            "type": m.get("type", ""), "title": m.get("title", ""),
            "origin_chat_id": m.get("origin_chat_id", ""),
            "origin_chat_title": m.get("origin_chat_title", "")}
    return items


def poll_once(cfg, dry_run=False, baseline=False):
    """One poll. Returns list of NEW item summaries (empty = stay asleep)."""
    items = collect(cfg["bridge_url"])
    state = load_state(cfg["state_file"])
    seen = set(state.get("seen", []))
    new = [items[k] for k in sorted(items) if k not in seen]
    if dry_run:
        return new
    # Prune keys that no longer exist so state stays small; a task that
    # leaves and re-enters pending (e.g. unblocked) wakes again.
    state["seen"] = sorted(items)
    state["agent"] = cfg["agent_id"]
    state["last_poll_at"] = time.time()
    save_state(cfg["state_file"], state)
    if baseline:
        return []
    if new:
        wake(cfg, new)
    return new


def wake(cfg, new_items):
    event = {"agent": cfg["agent_id"], "new_items": new_items,
             "bridge_url": cfg["bridge_url"]}
    payload = json.dumps(event, ensure_ascii=False)
    env = dict(os.environ, CHECKER_EVENT=payload,
               CHECKER_AGENT=cfg["agent_id"])
    print(f"[checker] {len(new_items)} new item(s) for agent "
          f"{cfg['agent_id']}: waking", flush=True)
    subprocess.run(cfg["wake_command"], shell=True, input=payload,
                   text=True, env=env, timeout=120)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bridge-url", default=os.environ.get(
        "BRIDGE_URL", "http://127.0.0.1:8790"))
    ap.add_argument("--agent", default=os.environ.get("AGENT_ID", ""))
    ap.add_argument("--wake-command", default=os.environ.get("WAKE_COMMAND", ""))
    ap.add_argument("--state-file", default=os.environ.get(
        "STATE_FILE", os.path.expanduser("~/.multi-muse-checker-state.json")))
    ap.add_argument("--poll-secs", type=int,
                    default=int(os.environ.get("POLL_SECS", "30")))
    ap.add_argument("--once", action="store_true", help="single poll, then exit")
    ap.add_argument("--dry-run", action="store_true",
                    help="print new items; run nothing; do not advance state")
    ap.add_argument("--baseline", action="store_true",
                    help="mark current items seen without waking, then exit")
    args = ap.parse_args(argv)
    if args.agent not in ("A", "B"):
        ap.error("AGENT_ID/--agent must be A or B (map to your two assistants)")
    if not args.wake_command and not (args.dry_run or args.baseline):
        ap.error("WAKE_COMMAND/--wake-command is required (your platform's "
                 "wake trigger); use --dry-run to test without it")
    cfg = {"bridge_url": args.bridge_url.rstrip("/"), "agent_id": args.agent,
           "wake_command": args.wake_command, "state_file": args.state_file}
    while True:
        try:
            new = poll_once(cfg, dry_run=args.dry_run, baseline=args.baseline)
            if args.dry_run:
                print(json.dumps({"agent": args.agent, "new_items": new},
                                 ensure_ascii=False, indent=1))
            elif args.baseline:
                print("[checker] baseline recorded; no wake")
            elif not new:
                print("[checker] nothing new", flush=True)
        except Exception as e:  # middleware unreachable: log, keep polling
            print(f"[checker] poll failed: {e}", file=sys.stderr, flush=True)
            if args.once or args.dry_run or args.baseline:
                return 1
        if args.once or args.dry_run or args.baseline:
            return 0
        time.sleep(max(5, args.poll_secs))


if __name__ == "__main__":
    raise SystemExit(main())
