# Changelog

All notable changes to this project are recorded here. Dates are
Hong Kong time.

## Unreleased

- Middleware v0.5.2: admin task delete (`DELETE /api/admin/tasks/<id>`,
  agent A only, transactional) and Dashboard decision buttons —
  structured `options` on `decision_request`, `decision_options` on
  BLOCKED tasks, `POST /api/tasks/<id>/decision` records the owner's
  pick, unblocks the task and enters the reporting queue. Dashboards
  are now read-only apart from recording a workflow decision; platform
  approval cards are never replaced.

- Assistant operating rules written into the spec and install guides:
  owner never the messenger, proactive dispatcher reporting, escalation
  content/scope/options, 20-minute stuck rule, auto-closeout,
  `depends_on` only for real dependencies, Space sync by install
  package.
- End-to-end loop-test acceptance checklist in the SelfHost guides.
- Heartbeat/quota reporting cadence documented.
- CI: middleware + checker tests and a scrub scan on every push/PR.
- `CONTRIBUTING` / `SECURITY` (English + Traditional Chinese),
  `CHANGELOG`, `NOTICE`.
- Bilingual completion: Chinese protocol spec, English dashboard
  install guide, Chinese record-repo template.

## 2026-12-25

- Record-repo layer: protocol guide (English + Traditional Chinese),
  `record-repo-template/`, `RECORD_REPO_URL` setup documented as an
  assistant-side setting, SelfHost guides treat the record repo as a
  formal layer (`b9ad1c6`).
- Dashboard Space install package published, genericised from
  production: read-only, dependency graph, phone-friendly (`419ac71`).
- SelfHost middleware and zero-token checker code published,
  genericised from production: six-state lifecycle, `depends_on` /
  `WAITING` with auto-release, reporting queue, circuit breakers,
  quota self-report, resource locks, self-update with rollback
  (`6539b25`).
- Traditional Chinese README with language switcher (`036d958`).
- Initial public release: story (Hong Kong / Taiwan / English),
  protocol spec, Lite design and known limitations (`445816d`).
