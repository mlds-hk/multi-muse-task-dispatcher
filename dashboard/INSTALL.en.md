# Dashboard install guide — for your Muse to execute

[繁體中文](INSTALL.md) | **English**

This is the complete source of the **Muse Space edition dashboard** for
Multi-Muse Task Dispatcher: read-only apart from decision buttons, no
approve button, phone-friendly, task dependency graph, BLOCKED content
with decision buttons, quota self-reports, heartbeats,
GPU locks. All data is read live from your own middleware (the
`selfhost/` one in this repo); nothing is mirrored into the Space
database.

**How to install: hand this `dashboard/` folder to your own Muse and
ask it to follow the steps below to create a new Space (or update your
existing dashboard Space). Do not rewrite it, do not design the layout
from scratch — use this source as-is; features and layout follow it.**

Markers: **[human]** = the owner must do or confirm it personally;
everything else Muse does itself.

## What's in the package

- All of `client/src/` (App, Widget, api, dependencyGraph, lang,
  spaceTarget, theme.css, widget-kit/)
- All of `server/src/` (actions.ts, schema.ts)
- `space.json`, `package.json`, `bunfig.toml`, `tsconfig.base.json`,
  `client/index.html`, `client/build.mjs`, `client/tsconfig.json`,
  `server/tsconfig.json`
- `README.md`, `INSTALL.md`, `INSTALL.en.md` (this file)

Not included: `app.db`, `node_modules`, `dist`, icon, any
token/secret. This dashboard has no tables of its own
(`server/src/schema.ts` is empty).

## Before installing

1. **[human]** You already have the middleware running (see
   `docs/SELFHOST.md` in this repo) and know its address and port on
   your private network (e.g. Tailscale; default port 8790).
2. **[human]** Confirm the middleware's source-IP allowlist includes
   your Muse VM's private-network IP — the dashboard's server action
   fetches from there, and the middleware tells assistants A/B apart by
   source IP, without a token. Not allowlisted means connection
   failure or a 403.
3. **[human]** Confirm network reachability: from your Muse's
   environment, `curl http://<your-middleware-address>:8790/api/status`
   should respond before you continue.

## Install steps (Muse executes)

1. Create a new Space via the artifact builder (or edit your existing
   dashboard Space; never hand-edit build output outside the builder),
   instructing the builder: **apply the `dashboard/` files into the
   Space unchanged, keeping the directory structure; features and
   layout follow the package — do not redesign, do not add or remove
   features.**
2. Apply all of `client/src/` and `server/src/`, plus the config files
   listed above.
3. Identity fields are your own; don't copy example values:
   - `space.json`: use your Space's `slug`; `name`, `targets`
     (mobile/desktop/widget) and `widgets` (default, refreshMinutes
     15) follow the package; if your `platformVersion` is already
     higher than the package's, keep the higher one — never downgrade.
   - `package.json`: use your own `name`; dependencies are the standard
     template set (React, TanStack Query, Drizzle, Recharts, Zod,
     Tailwind) — **no new packages needed**.
4. **[human confirms the address]** Change the config constant at the
   top of `server/src/actions.ts`: `MIDDLEWARE_BASE_URL` from
   `"http://YOUR-SERVER-IP:8790"` to your middleware's real address.
   This is the only address to change in the whole package.
5. If updating an existing Space: don't touch `app.db`, `drizzle/` or
   the icon — no schema change, no migration needed.
6. Build + audit, run the verification checklist below; all items pass
   before calling it done.

## Backend connection notes

- The frontend cannot fetch a private IP directly (mixed content +
  CORS + private-network restrictions), so the server action in
  `server/src/actions.ts` fetches through the egress tunnel proxy
  (`hatch-egress-proxy:3130`). That pattern is already in the package;
  use it as-is.
- Read endpoints: `/api/status`, `/api/pending`,
  `/api/tasks?owner=A|B&status=...`, `/api/tasks/<id>`. Three actions:
  `getDashboard` and `getTask` read-only; `submitDecision` is the only
  write, recording the owner's workflow decision on a BLOCKED task
  (POST `/api/tasks/<id>/decision`).
- Task shape (parsed defensively in code; missing older fields won't
  break it):
  - Status `WAITING`: held until dependencies finish; included in
    counts.
  - Every task carries `depends_on: string[]` and
    `waiting_on: {id, title, status}[]`; the dependency graph layers
    by dependency depth (upstream on top, arrows down, same row can run
    in parallel), and the whole section hides when there are no
    dependencies.
- If the middleware is unreachable, show a clear error — no fake data,
  no pretending to be live. Do not change that behaviour.
- **Never add an approve button.** Platform approvals belong to your
  assistant platform and no dashboard button can replace them. Decision
  buttons record a workflow decision only: shown only when
  `decision_options` is non-empty, with a confirmation panel; success
  refreshes and shows the recorded choice, failure shows the reason.
  Keep the boundary fine print.

## Verification checklist (confirm each item before finishing)

- [ ] Phone width and desktop width: no overflow, no horizontal
      scrolling, nothing cropped
- [ ] WAITING tasks land in the "waiting" group; statistics include
      WAITING
- [ ] WAITING cards say what they are waiting on (upstream title)
- [ ] Dependency graph section appears when dependencies exist; hidden
      when they don't
- [ ] Chinese/English switch works (top of page; widget follows the
      same choice)
- [ ] Read-only apart from decision buttons: no approve button; a
      BLOCKED task with `decision_options` shows decision buttons,
      confirming records the decision, unblocks, and shows it recorded;
      failure shows the reason
- [ ] Widget works (one line: is any job running; BLOCKED alerts
      first)
- [ ] 30-second auto-refresh + manual refresh work; unreachable
      middleware shows an error, not fake data
- [ ] `MIDDLEWARE_BASE_URL` is your middleware's real address, not the
      example value
