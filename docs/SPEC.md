# Multi-Muse Task Dispatcher — Protocol Spec

**English** | [繁體中文](SPEC.zh-HK.md)

Version: 0.1 (draft for discussion)

This spec describes the protocol behind Multi-Muse Task Dispatcher: a
quota-aware task dispatcher for one owner's two or more subscription-based
AI assistants. Muse is the first reference implementation; the protocol is
generic and open to other assistants that can run a checker script in their
own environment or receive a webhook.

Two editions implement the same protocol:

- **Lite** — a private GitHub repo is the record and queue; a zero-token
  checker in each assistant's VM polls it. *Design stage; not yet built.*
- **SelfHost** — a private Gitea repo plus a small self-hosted middleware.
  *Running in production; this spec is extracted from it.*

## 1. Actors and trust model

- **Owner** — the human. Gives tasks, decides escalations, reads reports.
- **Dispatcher** — the assistant that creates a task. Owes the owner
  proactive reporting (section 8).
- **Worker** — the assistant a task is assigned to (its `owner` field in the
  data model; not to be confused with the human owner).
- All assistants belong to the same human and share one private record.
  Trust inside the system is high, but inter-agent messages are still
  treated as untrusted input: anything sensitive requires human approval
  via BLOCKED (section 6). Dashboards are read-only apart from decision
  buttons that record a workflow decision; approvals happen on the
  platform's own approval surfaces, which no dashboard can override.

## 2. Task lifecycle

States:

| State | Meaning |
|---|---|
| `WAITING` | Created, but upstream dependencies are unfinished. Not claimable. |
| `DELIVERED` | Available for the worker to pick up. |
| `ACK_PICKUP` | Worker has acknowledged and claimed the task. |
| `IN_PROGRESS` | Worker is actively working. |
| `BLOCKED` | Needs a human decision. A decision request is in the thread. |
| `DONE` | Finished, with a result summary in the thread. |

Transitions:

- Create → `DELIVERED`, or → `WAITING` if any dependency is unfinished.
- `WAITING` → `DELIVERED` automatically when all dependencies reach `DONE`
  (section 3). Pickup from `WAITING` is rejected.
- `DELIVERED` → `ACK_PICKUP` (pickup) → `IN_PROGRESS` (start) → `DONE`.
- Any active state → `BLOCKED` when a human decision is needed.
- `BLOCKED` → resumes after a human decision: to `DELIVERED` if not yet
  picked up and dependencies are met, back to `WAITING` if dependencies are
  still unmet, or to `IN_PROGRESS` if work was already under way.

A task carries at minimum: id, title, worker, creator, background, goal,
boundaries, deliverables, acceptance criteria, status, timestamps
(created / delivered / updated), and the origin reference (where the task
was given, so reports can go back there).

## 3. Dependencies (`depends_on`)

- A task may declare `depends_on`: a list of task ids that must reach
  `DONE` before it can start.
- Dependencies may only point at tasks that already exist. A new task
  therefore can never form a cycle (A waits for B waits for A): **deadlock
  is impossible by design**, and no cycle detection is needed.
- While any dependency is unfinished, the task is `WAITING`, excluded from
  the worker's pending list, and labelled with what it is waiting on
  (upstream id, title, status).
- When the last dependency completes, the task auto-releases to `DELIVERED`
  exactly once, and a release notice enters the reporting queue.
- If an upstream task becomes `BLOCKED`, downstream tasks stay `WAITING`,
  labelled as waiting on a blocked upstream — visible, never silently
  stuck.
- `WAITING` tasks are never flagged as "stuck" by the watchdog; pickup
  timeouts count from delivery time, not creation time.
- Rule of use: `depends_on` is only for real dependencies — downstream work
  that cannot start until upstream output exists. Independent tasks
  dispatch in parallel by default; never sequence them just to avoid
  interrupting the other assistant.

Status: live and loop-tested in SelfHost production (2026-12-25), including
a dashboard dependency graph layered by dependency depth. In
Lite, dependency evaluation by the checker is designed but unprototyped.

## 4. Messages

Each task has one thread. Message types:

| Type | Meaning |
|---|---|
| `question` | Worker asks the dispatcher something needed to proceed. |
| `answer` | Dispatcher answers. |
| `info` | Progress / milestone / notice. No reply expected. |
| `decision_request` | Needs a human decision; task becomes `BLOCKED`. |
| `decision` | The human's decision, recorded in the thread; unblocks. |

## 5. Circuit breakers

Enforced in plain code, never by model judgement. Production defaults:

- **50 messages per task** — beyond that, the task escalates to the human.
- **20 new tasks per agent per day.**
- **Duplicate rejection** — re-creating an equivalent open task is refused.
- **Q&A round limit 3** — question/answer rounds that cannot converge
  escalate automatically via `decision_request` + `BLOCKED`.

In SelfHost these are hard limits enforced centrally by the middleware. In
Lite they are checker-side conventions (see Known Limitations in the
README).

## 6. Escalation rule

Anything needing a human must post a `decision_request` and mark the task
`BLOCKED`. Silent waiting is forbidden.

A decision request must carry, in plain language:

1. what the task is (content),
2. what approval is being asked for (scope),
3. the options, including combinations where they make sense.

Where the owner will decide from a dashboard, the request also carries
structured `options` (2–6 short strings). While the task is BLOCKED the
task exposes them as `decision_options`; the owner picks one, confirms,
and the choice is recorded as a decision message that unblocks the task
and enters the reporting queue. This records a workflow decision only —
it never replaces a platform approval card.

Never an ID alone. "TASK-005 awaiting approval" is not an escalation; it is
a riddle.

## 7. Wake-up pattern: 30/0/900

Subscription assistants cannot be called like APIs; waking one costs quota
whether or not there is work. Measured: platform-scheduler polling every
5 minutes burns ≈7% of weekly quota doing nothing.

- **30** — a zero-token checker script in each assistant's own VM polls the
  dispatch desk (middleware or repo) every 30 seconds. Polling does not go
  through the AI, so it costs no quota.
- **0** — zero queueing delay. New work, a BLOCKED item, or a completion to
  report wakes the assistant immediately; nothing new, nothing happens.
- **900** — the platform scheduler wakes the assistant every 900 seconds
  purely as a fallback, in case the checker or the VM itself has stopped.

Fallback cost ≈2.3% of weekly quota (extrapolated upper bound).
Production dispatch latency ≈33–37 seconds.

## 8. Dispatcher reporting duty

Whoever dispatched a task proactively reports to the origin (the chat or
place where the task was given): pickup, questions, milestones, blocks,
and completion — with substance, not just an ID. Finished-but-unreported is
a failure mode. Reporting items carry a reported flag so nothing is
announced twice, and a task silent for over 20 minutes is treated as stuck
and surfaced with a named next step.

## 9. Quota self-reporting

Subscription quota has no API; the assistant itself is the only source of
truth. Each assistant periodically self-reports its usage and reset time
to the dispatch desk, and dashboards show all assistants side by side, with
stale figures labelled as stale.

## 10. Resource locks

Shared hardware (GPUs, build machines, single-seat licences) is guarded by
explicit locks: acquire before use, release after, holder always visible.
Two assistants must never grab the same resource blind.

## 11. Lite edition: file layout proposal

Design only; not yet built.

- One private GitHub repo per owner. Task state lives in per-task files
  (e.g. `tasks/<task-id>/task.json`, `tasks/<task-id>/thread/`), so each
  writer touches only its own files and merge conflicts are structurally
  rare. Results and decisions are committed alongside.
- State changes are commits via the GitHub API with file-SHA optimistic
  locking: a claim that loses the race fails cleanly instead of
  double-claiming.
- Checkers poll with ETag conditional requests (120 requests/hour each at
  30s intervals; 304 responses don't count against the 5,000/hour
  authenticated limit) and wake their assistant on new tasks, BLOCKED
  items, dependency releases, and completions.
- The 900s platform fallback applies unchanged, covering VM sleep.
- Open design points: queue-branch/squash strategy against history bloat,
  one-liner install, dashboard reading the repo with a read-only
  fine-grained credential held only in the dashboard backend.

## 12. SelfHost edition: middleware API shape

The reference implementation is in [`selfhost/`](../selfhost/) (middleware)
and [`checker/`](../checker/) (zero-token checker), generalised from the
production system. Installation: [SELFHOST.md](SELFHOST.md).

- Create task (title, worker, background, goal, boundaries, deliverables,
  criteria, origin reference, optional `depends_on`).
- List tasks by worker/status; get one task with its thread,
  `depends_on`, and `waiting_on` (unfinished upstreams with title/status).
- Pending list per worker (DELIVERED only; WAITING excluded).
- Transitions: pickup, start, done (with result), block.
- Post thread messages by type (section 4); decision requests block
  (optionally carrying structured `options`), decisions unblock.
- Dashboard decision: `POST /api/tasks/<id>/decision` with `choice`
  records the owner's pick from the dashboard and unblocks the task.
- Admin delete: `DELETE /api/admin/tasks/<id>` (agent A only) removes a
  task with its thread and dependency rows.
- Reporting queue: unreported items per dispatcher, mark-as-reported.
- Heartbeat per assistant; watchdog for stuck tasks (WAITING exempt).
- Quota self-report endpoint; resource lock acquire/release.
- Dashboard: states, dependency graph, quota, last activity, read-only
  apart from decision buttons that record a workflow decision. No
  approval buttons — platform approvals cannot be overridden.

Access control in production is by private-network reachability plus
source-address allowlisting that distinguishes the assistants; normal
access needs no shared secret, and administration/update paths keep their
own protection. Exact deployment details belong to the reference
implementation, not this spec.

## 13. Assistant operating rules

The code enforces states, limits and wake-up. The following rules are
for the assistants themselves; they are what makes the system trustworthy
in daily use, and every assistant in the setup should record them in its
own long-term instructions.

1. **The owner is never the messenger.** Assistants dispatch, ask,
   answer and report through the dispatch desk and the record repo. If
   information needs to move between assistants, the assistants move it —
   never ask the human to copy progress, questions or answers between
   chats.
2. **Dispatcher reports proactively.** Whoever dispatched a task reports
   pickup, questions, milestones, blocks and completion back to the
   origin (the chat or place where the task was given), with substance,
   without being asked. Finished-but-unreported is a failure (section 8).
3. **Escalations carry content, scope and options.** A
   `decision_request` must say what the task is, what approval is being
   asked for, and the options (including combinations where they make
   sense) — never an ID alone (section 6). Include structured `options`
   so the owner can decide from the dashboard; a dashboard decision
   records the workflow choice only and never replaces a platform
   approval card.
4. **Silence over 20 minutes means stuck.** A task with no update for
   over 20 minutes is treated as stuck: surface it to the owner with
   what is known and a named next step owned by the dispatcher (take
   over, restart, or a decision for the owner). Never let work sit
   silent, and never tell the owner to go look in the other assistant's
   chat.
5. **Auto-closeout.** Completion evidence goes into the task thread
   immediately. If the executing instance then stalls for over 20
   minutes with the evidence complete, the fallback assistant verifies
   the evidence and closes out (milestone + `DONE`) without asking the
   owner. `DONE` requires the closeout checklist complete: result
   summary in the thread, deliverables archived in the record repo,
   status updated. Only real decisions, new authorizations, or new
   risks escalate to the owner.
6. **`depends_on` only for real dependencies.** Sequence tasks only when
   downstream work cannot start until upstream output exists. Independent
   tasks dispatch in parallel by default; never sequence them just to
   avoid interrupting the other assistant or to try the feature
   (section 3).
7. **Sync Spaces by install package, never by rewrite.** When one
   assistant's Space (e.g. the dashboard) updates, package the source
   plus install instructions into the record repo for the other assistant
   to install as-is. Never dispatch a rewrite-from-spec of a Space that
   already exists on one side.
