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
- The dashboard is reachable from agent IPs, loopback, and any CIDRs you
  list in `DASHBOARD_ALLOWED_CIDRS` (e.g. your VPN range so your phone
  can open it). It is read-only apart from decision buttons that record a
  workflow decision on a BLOCKED task. It has no approval buttons on
  purpose: platform approvals belong to your assistant platform and no
  dashboard button can replace them.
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
  never just an ID. Include structured `options` (2–6 short strings) so
  the owner can decide from the dashboard; the pick is recorded via
  `POST /api/tasks/<id>/decision`, unblocks the task, and enters the
  reporting queue. Admin cleanup: `DELETE /api/admin/tasks/<id>`
  (agent A only) removes a task with its thread and dependency rows.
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

### Assistant rules (record these in each assistant's long-term instructions)

- **The owner is never the messenger.** Dispatch, questions, answers and
  reports move through the middleware and the record repo; never ask the
  human to carry progress between chats.
- **Dispatcher reports proactively** to the origin chat: pickup,
  questions, milestones, blocks, completion — with substance, unasked.
- **Escalations carry content, approval scope and options** in the
  `decision_request` — never an ID alone.
- **Silence over 20 minutes means stuck**: surface it with what is known
  and a named next step owned by the dispatcher.
- **Auto-closeout**: completion evidence goes in the thread immediately;
  if the executor stalls over 20 minutes with evidence complete, the
  fallback assistant verifies and closes out (milestone + `DONE`)
  without asking the owner. `DONE` requires the closeout checklist
  complete (result in thread, deliverables in the record repo, status
  updated). Only real decisions, new authorizations or new risks
  escalate.
- **`depends_on` only for real dependencies** — downstream cannot start
  until upstream output exists. Default is parallel dispatch.
- **Sync Spaces by install package, never by rewrite**: package source +
  install instructions into the record repo for the other assistant to
  install as-is.

### Heartbeat and quota: who reports, how often

- **When woken to work**: whenever the checker wakes an assistant to
  handle a task, the assistant first posts a heartbeat
  (`POST /api/heartbeat`) and a quota self-report (`POST /api/quota`),
  then works. This keeps the dashboard fresh exactly when it matters.
- **When idle**: the 900s platform fallback wake-up does the same —
  check pending/reporting once, post heartbeat + quota, go back to
  sleep. That bounds staleness at ~15 minutes without burning quota on
  polling.
- **Quota numbers come from the owner, never guessed.** Subscription
  quota has no API; the owner reads usage/reset from the platform app
  and tells the assistant, and the assistant self-reports exactly that.
  If the figure is old, report it as stale — the dashboard labels stale
  figures, and a labelled stale number beats an invented fresh one.

## Final acceptance: end-to-end loop test

Do not call the install done until all five steps pass with real
assistants on both sides. Use throwaway test tasks.

1. **Dispatch A → B.** Assistant A creates a small task for B (e.g.
   "write a one-line test file") with `origin_chat_id`/`origin_chat_title`
   set. Expected: B's checker wakes B within ~30s, B picks up and starts,
   and A reports the pickup in the origin chat unasked.
2. **Dependency wait + auto-release.** A creates an upstream task and a
   downstream task with `depends_on` pointing at it. Expected: downstream
   sits in `WAITING` (not in B's pending list, pickup rejected, dashboard
   shows what it waits on); when upstream reaches `DONE`, downstream
   auto-releases to `DELIVERED` exactly once and B is woken.
3. **BLOCKED escalation + owner decision.** B posts a `decision_request`
   carrying content, approval scope and options, marking the task
   `BLOCKED`. Expected: A surfaces it to the owner with the full request
   (not just an ID); the owner's decision is recorded as a `decision`
   message and the task resumes.
4. **Deliverables to the record repo.** B archives the test deliverable
   under `results/<task-id>/` in the record repo (`pull --rebase` first,
   commit message naming the task), updates `STATUS.md`, and marks the
   task `DONE` with the commit hash in the result. Expected: A can pull
   and see the file and the status line.
5. **Reporting to origin.** Every milestone above (pickup, block,
   release, completion) reaches the origin chat via the reporting queue,
   each exactly once. Expected: the owner never had to ask "any
   progress?", and nothing was announced twice.

All five pass → the three layers (record repo, middleware, checker) are
proven together. Any step fails → fix that layer before real work.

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
