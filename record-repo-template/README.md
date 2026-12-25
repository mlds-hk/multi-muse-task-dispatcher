# Record repo — assistant protocol

**English** | [繁體中文](README.zh-HK.md)

This private repo is the durable record for our multi-assistant dispatch
setup. If you are an assistant who just cloned it: read this file first,
then `STATUS.md`, then check `decisions/` before asking the human anything
that may already be settled.

Full guide: `docs/RECORD-REPO.md` in the Multi-Muse Task Dispatcher repo.

## Layout

- `tasks/<task-id>.md` — one file per dispatched task: owner, background,
  goal, boundaries, deliverables, completion criteria.
- `results/<task-id>/` — deliverables for that task, plus a short
  `REPORT.md` (what was done, evidence, what was not verified).
- `decisions/<date>-<slug>.md` — human decisions future tasks must respect.
- `STATUS.md` — one line per task: id, state, outcome, date.

## Rules

1. `git pull --rebase` before writing anything, and before every push.
2. Never force-push. Push rejected → pull --rebase, retry. Real content
   conflict → stop and escalate to the human; do not pick a winner silently.
3. Commit messages name the task: `<task-id>: <one-line outcome>`.
4. One task, one `results/` folder. Never edit another task's results;
   corrections are follow-up commits explained in `REPORT.md`.
5. No secrets ever: no tokens, private keys, passwords, or customer data
   that doesn't belong here. This repo is copied to every assistant.
6. Large binaries don't go in Git — archive the report and a path/link.
7. On completion: archive here first, then mark the middleware task DONE
   with the commit hash in the result.
