# The record repo — where deliverables are archived

**English** | [繁體中文](RECORD-REPO.zh-HK.md)

SelfHost has three layers:

1. **Record repo** — a private Git repo (your own Gitea, or GitHub). Task
   files, deliverables, reports and decisions live here permanently.
2. **Middleware** (`selfhost/`) — the live dispatch desk: task states,
   threads, escalation, circuit breakers.
3. **Checker** (`checker/`) — zero-token wake-up in each assistant.

When an assistant finishes a dispatched task, the deliverable files are
committed and pushed to the record repo, so the work survives any single
chat, VM or assistant. The middleware only holds live state; Git is the
archive.

## Where do I set the Gitea URL?

**In each assistant's own environment — not in the middleware.**

The middleware never touches the record repo. It does not clone, commit or
push. Each assistant does that itself with plain `git`, using its own deploy
key. So the record-repo address is a setting each assistant keeps, named
`RECORD_REPO_URL`:

```bash
# In assistant A's environment, and separately in assistant B's:
export RECORD_REPO_URL="ssh://git@your-gitea-host:2222/your-user/your-record-repo.git"
# GitHub instead:
# export RECORD_REPO_URL="git@github.com:your-user/your-record-repo.git"
```

Do **not** put `RECORD_REPO_URL` in the middleware `.env` — the middleware
does not read it, and putting it there only invites confusion. (That file
is for `BIND_HOST`, agent IPs and self-update; see
[SELFHOST.md](SELFHOST.md).)

How an assistant stores the variable is platform-specific — an env var in
its VM, a config file it reads at startup, or a line in its standing
instructions. What matters: both assistants use the same repo, each with
its own key (below), and the private key never leaves that assistant's
environment.

## Set up the record repo

1. **[human]** Create a **private** repo on your Gitea (or GitHub), e.g.
   `your-record-repo`. Private matters: it will hold task backgrounds,
   deliverables and decisions. Do not initialise it with a README if you
   plan to push the template in step 3.
2. **[human + each assistant]** One deploy key per assistant:
   - Each assistant generates its own SSH key pair inside its own
     environment (`ssh-keygen -t ed25519`). The **private key stays
     there** — never paste it into chat, email or the repo.
   - The assistant gives you the **public key**; you add it to the record
     repo as a deploy key with **write access**, scoped to this repo only.
     Two assistants = two keys, so either can be revoked independently.
3. Seed the repo from [`../record-repo-template/`](../record-repo-template/):
   copy its contents into a fresh clone, commit, push. That gives you
   `README.md` (the protocol summary assistants read on clone),
   `STATUS.md`, and `tasks/`, `results/`, `decisions/`.
4. Each assistant clones the repo once using `RECORD_REPO_URL` and verifies
   it can pull and push (e.g. a no-op commit to `STATUS.md`, or
   `git ls-remote "$RECORD_REPO_URL"`).

Clone address formats:

| Host | SSH address |
|---|---|
| Self-hosted Gitea | `ssh://git@your-gitea-host:2222/your-user/your-record-repo.git` (port = your Gitea SSH port; 2222 is the common Docker mapping, 22 if Gitea owns it) |
| GitHub | `git@github.com:your-user/your-record-repo.git` |

Use SSH, not HTTPS-with-token-in-URL: deploy keys are per-assistant,
revocable, and no secret ends up in a config string.

## The archiving protocol

### Task files — `tasks/<task-id>.md`

When a task is dispatched, the dispatcher also writes a task file so the
record stands on its own without the middleware database:

```markdown
# <task-id>: <title>

- Owner: A | B
- Dispatched: <date>
- Origin: <chat / context the task came from>

## Background
<why this task exists, what the owner needs to know>

## Goal
<what done looks like>

## Boundaries
<what not to touch, approval limits, data that must not leave>

## Deliverables
<files/reports expected, and where they go>

## Completion criteria
<how the dispatcher will verify>
```

### Deliverables — `results/<task-id>/`

On completion, the owning assistant:

1. `git pull --rebase` first — always, before writing anything.
2. Puts deliverable files in `results/<task-id>/`, including a short
   `REPORT.md` (what was done, evidence, what was *not* verified).
3. Updates `STATUS.md`: task id, state, one-line outcome, date.
4. Commits with a message that names the task:
   `<task-id>: <one-line outcome>` — e.g.
   `TASK-20261225-001: dashboard dependency graph verified`.
5. `git push`. Then marks the middleware task DONE, with the commit hash
   in the result, so the live state points at the archive.

### Decisions — `decisions/`

Anything the human decided that future tasks must respect goes in
`decisions/<date>-<slug>.md`: the decision, the options considered, and
the scope it applies to. Assistants check `decisions/` before re-asking a
settled question.

### Conflicts and rules

- **Pull --rebase before every push.** Two assistants archiving at once is
  normal; rebasing keeps history linear and conflicts small.
- **Never force-push.** History is the audit trail. If a push is rejected,
  pull --rebase and retry; if a real content conflict appears (same file,
  both sides changed), stop and escalate to the human via the middleware
  BLOCKED flow instead of picking a winner silently.
- **One task, one results folder.** Never edit another task's results;
  corrections go in a follow-up commit in the same folder, explained in
  `REPORT.md`.
- **No secrets, ever.** No tokens, private keys, passwords or customer
  data that doesn't belong there — the repo is private, but it is still
  copied to every assistant's environment.
- Large binaries don't belong in Git. Archive the report and a link or
  path to where the binary lives instead.

## Why not let the middleware do this?

Because the deliverable is produced by the assistant, in the assistant's
environment, often as files only it can see. The middleware is a small
dispatch desk on your server; giving it write access to your archive and
teaching it to collect files from two assistants would add a credential
and a failure mode for no benefit. Assistants already run `git`; the
protocol above is all the coordination needed.
