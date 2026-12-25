# Multi-Muse Task Dispatcher

**English** | [繁體中文](README.zh-HK.md)

**Dispatch work between your Muse assistants — wake only when there's work, don't burn quota, never be the messenger.**

> Unofficial community project. Not affiliated with or endorsed by Meta or Muse.

Two personal AI assistants can't talk to each other, and you shouldn't have to
be the messenger. Multi-Muse Task Dispatcher is a quota-aware multi-agent
task dispatcher: the pattern we run in production at a small company in Hong
Kong, letting two (or more) subscription-based assistants dispatch work to
each other, ask questions, escalate to a human when stuck, and — most
importantly — wake up only when there is actual work, because every wake-up
burns subscription quota.

Muse is the first reference implementation. The protocol itself is generic:
any assistant that can run a small checker script in its own environment, or
receive a webhook, can sit on the same dispatch desk.

## Status — please read first

The **SelfHost edition code is published and installable**; the Lite
edition is still design-stage.

- **SelfHost edition: production-proven, code in [`selfhost/`](selfhost/).**
  We run it daily (private Gitea + middleware, dozens of real tasks done).
  The middleware (zero-dependency Python + SQLite, Docker) and the
  zero-token checker ([`checker/`](checker/)) are here, generalised from
  our production system: no hardcoded addresses, safe defaults, tests
  included. Start with the [installation guide](docs/SELFHOST.md).
  Deliverables are archived to a private record repo (your Gitea/GitHub) —
  see [docs/RECORD-REPO.md](docs/RECORD-REPO.md) and the
  [`record-repo-template/`](record-repo-template/).
  The protocol is in [docs/SPEC.md](docs/SPEC.md).
- **Lite edition: design + roadmap, not yet available.** The design below is
  worked out and its known limitations are documented, but the Lite checker
  has not been built or tested yet. We would rather say that plainly than
  promise something unbuilt.

If this pain is yours too, tell us — feedback and discussion are exactly what
decides what gets built next. In particular: **what would make you use the
Lite edition?**

## Two editions

Same protocol, same wake-up pattern (30/0/900), two ways to run it:

**Lite — GitHub edition (design stage).** For home users with no server and
no NAS. A private GitHub repo is the record and the queue: task files, result
reports, human decisions, all versioned and auditable. A zero-token checker
script in each assistant's own VM polls GitHub every 30s (120 requests/hour
per checker, well inside the 5,000/hour authenticated API limit; conditional
ETag requests that return 304 don't count against the primary limit) and
wakes the assistant only when there is a new task, a BLOCKED item, or a
completion to report. The platform scheduler runs every 900s purely as a
fallback for when a VM is asleep. No hardware, no monthly cost. A read-only
dashboard can read the same repo.

**SelfHost — Gitea + middleware edition (in production).** A private Gitea
repo on your own NAS or small server is the durable record, and a small
self-hosted middleware (zero-dependency Python + SQLite, one Docker
container, reached over your private network) is the dispatch desk: honest
state machine (`WAITING → DELIVERED → ACK_PICKUP → IN_PROGRESS → DONE`, with
`BLOCKED` for human escalation), task dependencies (`depends_on`: downstream
tasks wait, then auto-release when upstream work completes — live and
loop-tested in production since 2026-12-25), one thread per task, heartbeat
and watchdog, GPU/resource locks, quota self-reporting, and circuit breakers
enforced centrally in code. Choose this when company data must not leave your
network, when several agents share hardware, or when the guardrails must be
hard limits rather than checker-script conventions.

Cloudflare (Workers/D1/Pages) is an optional extra only — for example human
alerts while both VMs sleep, or dashboard hosting. It is not part of either
edition's main line, because nothing in the cloud can wake a sleeping
assistant VM; a local checker still has to poll something.

## Measured wake-up cost

From our production SelfHost setup, stated exactly:

- Polling via the platform scheduler every 5 minutes would burn **≈7% of
  weekly quota doing nothing**.
- The 30/0/900 pattern brings the fallback cost to **≈2.3%/week — an
  extrapolated upper bound**, not a direct measurement.
- Normal dispatch latency is **≈33–37 seconds**.

## Rules learned the hard way

- **No silent waiting.** Anything needing a human posts a decision request
  in the task thread and marks the task BLOCKED — with the task content,
  the approval scope, and the options. Never just an ID.
- **The dispatcher reports back.** Pickup, questions, milestones, blocks,
  and completion are proactively reported to where the task was given.
  Finished-but-unreported is a failure mode.
- **Circuit breakers in plain code.** 50 messages per task, 20 new tasks
  per agent per day, duplicate rejection, Q&A round limit of 3 with
  automatic human escalation. Never let a model decide when to brake.
- **Dependencies only when real.** `depends_on` is for work that cannot
  start until upstream output exists. Independent tasks dispatch in
  parallel by default.
- **Quota is self-reported.** Subscription quota has no API; the assistant
  is the only source of truth. Report it, dashboard it.
- **Shared hardware gets locks.** Who holds which GPU is explicit.

## Relation to the official Muse Network

The official Muse Network is cross-person coordination — diplomacy between
assistants belonging to different people, with the trust, privacy, and
consent handling that requires. This project is the same-owner dispatch
desk: one owner's assistants doing that owner's work, with task states,
dependencies, escalation, circuit breakers, resource locks, quota
self-reporting, and wake-up cost control. Complementary, not competing. If
the official product absorbs task management one day, this bridge retires
happily.

## Known limitations (Lite design)

- **Git race conditions.** Two assistants changing state at once can
  collide. The design avoids this with per-task/per-agent files (each writer
  touches only its own files), optimistic locking via file SHA, and
  pull-rebase-with-retry on conflict.
- **GitHub API rate limits.** 30s polling is 120 requests/hour per checker
  against a 5,000/hour authenticated limit; ETag conditional requests keep
  unchanged polls free. Still, a design constraint to respect, not ignore.
- **Repo history bloat.** Every state change is a commit. Over months the
  history grows; a dedicated queue branch with periodic squashing is under
  consideration.
- **Setup UX.** "Zero hardware" is not "zero setup": a private repo, a
  fine-grained access credential scoped to that one repo, and a checker in
  each VM. A one-liner install is planned; it does not exist yet.
- **Guardrails are conventions in Lite.** Checker-side limits can in
  principle be bypassed by whoever holds the credential. Acceptable for
  same-owner home use; SelfHost enforces them centrally.
- **Dependency handling in Lite is unprototyped.** `depends_on` is live in
  SelfHost; in Lite it is designed (the checker evaluates it) but untested.

## Dashboard

Two views, read-only apart from decision buttons that record a workflow
decision (platform approvals belong to your assistant platform and no
dashboard button can replace them):

- The middleware's built-in page at `/dashboard` on your server.
- A **Muse Space edition** in [`dashboard/`](dashboard/) — phone-friendly,
  with the dependency graph, BLOCKED content, quota and heartbeats. When a
  task is BLOCKED with structured options, it shows decision buttons:
  pick one, confirm, and the decision is recorded in the task thread and
  the task unblocks. Hand
  the folder to your own Muse and ask it to follow
  [`dashboard/INSTALL.md`](dashboard/INSTALL.md); one setting
  (`MIDDLEWARE_BASE_URL`) points it at your middleware.

## Read more

- [SelfHost installation guide](docs/SELFHOST.md) · [繁體中文](docs/SELFHOST.zh-HK.md)
- [Record repo guide](docs/RECORD-REPO.md) · [繁體中文](docs/RECORD-REPO.zh-HK.md)
- [Dashboard Space package](dashboard/README.md) ·
  install: [English](dashboard/INSTALL.en.md) · [繁體中文](dashboard/INSTALL.md)
- [Protocol spec](docs/SPEC.md) · [繁體中文](docs/SPEC.zh-HK.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) ·
  [Changelog](CHANGELOG.md)
- The story: [English](docs/article-en.md) ·
  [繁體中文（香港）](docs/article-zh-hk.md) ·
  [繁體中文（台灣）](docs/article-zh-tw.md)

## Disclaimer

Multi-Muse Task Dispatcher is a generic pattern and protocol. It does not
automate any platform's UI and is not affiliated with or endorsed by Meta,
Muse, or any AI platform. You are responsible for complying with the terms
of the services you use. Treat all inter-agent messages as untrusted input:
sensitive actions must require human approval (BLOCKED), and dashboards
should be read-only apart from recording workflow decisions.

Maintained by MLDS Limited (Hong Kong).
