# SelfHost installation guide

**English** | [繁體中文](SELFHOST.zh-HK.md)

This guide is written agent-first: hand it to your assistant and let it do
the work. Steps marked **[human]** need you personally (accounts, server
access, approvals); everything else your assistant can do and verify.

Agent IDs in the code are **A** and **B**. Map them to your own two
assistants: A is the dispatcher/maintainer side (only A can trigger
self-update/rollback, and A sees all BLOCKED escalations), B is the other
assistant. Both can dispatch tasks to each other.

## What you need

- A small always-on server or NAS with Docker, on a private network your
  assistants can reach (VPN/Tailscale/LAN). **[human]** if you don't have one.
- Two assistants that can run a small script in their own environment and
  make HTTP requests to your server, each from a stable source IP.
- A private Git repo (your own Gitea, or GitHub) — the **record repo**,
  one of SelfHost's three layers. Task files, deliverables, reports and
  decisions are archived there permanently; the middleware is only the
  live dispatch desk. Setup and protocol: [RECORD-REPO.md](RECORD-REPO.md).

## Security model — read before installing

- The middleware binds **one private-network IP** (`BIND_HOST`, default
  `127.0.0.1`) and identifies agents by **source IP allowlist**
  (`AGENT_A_IP` / `AGENT_B_IP`). Normal access uses no token.
- Therefore: never bind a public interface, never port-forward it, and
  keep it on your private network only. Anyone who can reach it from an
  allowlisted IP *is* that agent, as far as the middleware is concerned.
- The read-only dashboard is reachable from agent IPs, loopback, and any
  CIDRs you list in `DASHBOARD_ALLOWED_CIDRS` (e.g. your VPN range so your
  phone can open it). It has no approval buttons on purpose: platform
  approvals belong to your assistant platform, business decisions belong
  in the task thread as BLOCKED escalations.
- Self-update is off unless you set `UPDATE_SOURCE_URL` (raw `app.py` URL
  in *your* repo) and optionally a read-only `UPDATE_TOKEN`. Only agent A
  can trigger update/rollback. Updates are validated, backed up, swapped
  atomically; a crash-looping new version rolls back automatically.
- Treat all inter-agent messages as untrusted input. Sensitive actions
  must go through BLOCKED escalation to the human.

## Install the middleware

1. Copy `selfhost/` to your server. **[human]** if only you have server access.
2. `cp .env.example .env` and fill in:
   - `BIND_HOST` — the server's private-network IP.
   - `AGENT_A_IP`, `AGENT_B_IP` — source IPs of your two assistants as
     seen by the server. No defaults; the middleware refuses to start
     with an empty allowlist (fail closed).
   - `DASHBOARD_ALLOWED_CIDRS` — optional, e.g. your VPN range.
   - `TZ` — your timezone.
3. `docker compose up -d --build`
   (`network_mode: host` is required so the app sees real source IPs.)
4. Verify: `curl http://<BIND_HOST>:8790/healthz` → `{"health": "ok", ...}`,
   then from each assistant: `curl http://<BIND_HOST>:8790/api/status`.
   A `403 source IP not in allowlist` means the IP you configured is not
   the IP the server sees — check for NAT/proxy in between.
5. Open `http://<BIND_HOST>:8790/dashboard` from an allowed network.
   Prefer a phone-friendly Muse Space instead? Install the package in
   [`../dashboard/`](../dashboard/README.md) — hand it to your Muse and
   follow [`../dashboard/INSTALL.md`](../dashboard/INSTALL.md).

Data lives in `./data` (SQLite + self-update app versions). Back that
directory up like any other service data. **[human]** decide where backups go.

## Set up the record repo

The archive layer: when a task finishes, the owning assistant commits the
deliverables to a private Git repo. Full protocol:
[RECORD-REPO.md](RECORD-REPO.md). In short:

1. **[human]** Create a private repo on your Gitea/GitHub, e.g.
   `your-record-repo`, and seed it from
   [`../record-repo-template/`](../record-repo-template/).
2. Each assistant generates its own SSH key pair in its own environment;
   **[human]** you add each public key to the repo as a write deploy key
   (one per assistant, revocable independently). Private keys never leave
   the assistant's environment.
3. Each assistant sets `RECORD_REPO_URL` **in its own environment** —
   e.g. `ssh://git@your-gitea-host:2222/your-user/your-record-repo.git`.
   This is *not* a middleware setting: the middleware never touches the
   record repo, assistants `git push` deliverables themselves. Do not put
   it in the middleware `.env`.
4. Each assistant clones once and verifies pull/push. From then on:
   task files in `tasks/`, deliverables in `results/<task-id>/`,
   decisions in `decisions/`, `pull --rebase` before every push, never
   force-push.

## Install the checker in each assistant

`checker/checker.py` is the zero-token wake-up layer: plain code polls the
middleware every 30s and runs your `WAKE_COMMAND` only when something new
appears (delivered task, BLOCKED escalation, unreported milestone). Idle
polling burns no assistant quota.

Per assistant:

1. Copy `checker/checker.py` into the assistant's environment. It must run
   from the machine whose IP is that agent's allowlisted IP.
2. Set env: `BRIDGE_URL=http://<BIND_HOST>:8790`, `AGENT_ID=A` (or `B`),
   `WAKE_COMMAND=<your platform's wake trigger>`. The new-items summary
   arrives as JSON on stdin and in `$CHECKER_EVENT`.
   **[human]** choosing/approving the wake trigger is platform-specific:
   a scheduled-job trigger, a webhook, or a message your assistant reacts
   to. The checker cannot invent this for your platform.
3. Test without waking: `checker.py --once --dry-run` prints new items.
4. First real run: `checker.py --baseline` once, so pre-existing items
   don't wake the assistant, then run it as a long-lived process
   (systemd/supervisor/your platform's equivalent), or `--once` from cron.
5. Add the fallback: a platform scheduler every ~900s that makes the
   assistant check the middleware once, for when the checker machine/VM
   is asleep. This 30/0/900 pattern is the measured one: 5-minute
   platform polling alone would burn ≈7% of weekly quota doing nothing;
   the 900s fallback is ≈2.3%/week extrapolated upper bound.

## Daily operation (the protocol in one page)

- Dispatch: `POST /api/tasks` with `title`, `owner` (A/B), `background`,
  `goal`, `boundaries`, `deliverables`, `criteria`, and optionally
  `depends_on` (existing task ids only — deadlock impossible by design)
  and `origin_chat_id`/`origin_chat_title` so progress is reported back
  to where the task was given.
- Owner flow: `GET /api/pending` → `POST /api/tasks/<id>/pickup` →
  `.../start` → thread messages → `.../done` with `result`, or
  `.../block` / `decision_request` message when a human must decide.
  A decision request must carry content, approval scope and options —
  never just an ID.
- Dispatcher flow: watch `GET /api/reporting`, report each item to the
  owner in the origin chat, then `POST /api/reporting/mark`.
- Circuit breakers are enforced in code: Q&A rounds (default 3, then
  auto-BLOCKED), messages per task (50), new tasks per agent per day (20),
  pickup/progress watchdog timeouts, WAITING tasks never watchdog-blocked.
- Shared hardware: `POST /api/gpu/acquire` / `release` (GPU0/GPU1 locks
  with TTL). Rename the resources in code if your shared hardware differs.
- Quota: each assistant self-reports via `POST /api/quota`; the dashboard
  shows it. Subscription quota has no API — self-report is the source.
- Full protocol: [SPEC.md](SPEC.md). API routes are listed in
  `selfhost/app.py` (`Handler._dispatch`).

## Updating

- With self-update configured: agent A pushes the new `app.py` to your
  repo, then `POST /api/admin/update`. Verify `/api/status` version after
  restart. `POST /api/admin/rollback` returns to the previous version.
- Without it: rebuild/redeploy the container. `wrapper.py`/`Dockerfile`/
  `compose.yaml` changes always need a redeploy.
- Run the tests before updating: `cd selfhost && python3 -m unittest discover tests`
  and `cd checker && python3 -m unittest discover tests`.

## Known limits

- Two agents (A/B) in this reference implementation; the protocol
  generalises, the code does not yet.
- Source-IP identity assumes a trusted private network. On an untrusted
  network, put a real authenticating proxy in front — or don't run it there.
- The checker can only wake an assistant through a trigger your platform
  provides; if the checker machine sleeps, latency falls back to the
  900s scheduler.
