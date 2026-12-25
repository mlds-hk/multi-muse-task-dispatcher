# Contributing

**English** | [繁體中文](CONTRIBUTING.zh-HK.md)

Thanks for your interest. This project is a generic pattern and protocol
for dispatching work between one owner's subscription-based AI
assistants, with a SelfHost reference implementation and a Lite design.

## Before you start

- Read [docs/SPEC.md](docs/SPEC.md) for the protocol and
  [docs/SELFHOST.md](docs/SELFHOST.md) for how the reference
  implementation is meant to run.
- Security issues go through [SECURITY.md](SECURITY.md), not public
  issues.
- This is an unofficial community project, not affiliated with or
  endorsed by Meta, Muse, or any AI platform. Please don't propose
  anything that automates a platform's UI or breaks its terms.

## Ground rules

- **No private data, ever.** No real IP addresses, hostnames, tokens,
  keys, customer data, or private-network details in code, docs, tests,
  issues or pull requests. Use placeholders (`YOUR-SERVER-IP`,
  `your-record-repo`). CI runs a scrub scan, but it is a safety net,
  not a substitute for care.
- **Guardrails live in code, not in model judgement.** Circuit breakers,
  state transitions and wake-up rules must be enforced by plain code.
  Changes that move a hard limit into "the assistant should…" wording
  will be asked to move it back.
- **Dashboards stay read-only apart from decision buttons** that record
  a workflow decision. No approval buttons: platform approvals belong
  to the assistant platform and cannot be replaced by a dashboard.
- **Fail closed.** Empty allowlists refuse to start; unreachable
  backends show errors, never fake data.

## Making changes

1. Open an issue first for anything beyond a small fix, so the design
   can be agreed before code is written.
2. Keep the middleware zero-dependency (Python standard library +
   SQLite). New dependencies need a strong justification.
3. Every code change comes with tests. Run both suites before pushing:

   ```
   cd selfhost && python3 -m unittest discover tests
   cd checker && python3 -m unittest discover tests
   ```

4. Docs are bilingual (English + Traditional Chinese, Hong Kong
   wording). If you change one language, change the other in the same
   pull request, or say explicitly in the PR that the counterpart needs
   updating.
5. Update [CHANGELOG.md](CHANGELOG.md) under "Unreleased".

## What is especially welcome

- Lite edition work (GitHub-repo queue + checker) following the design
  in the spec — discuss in an issue first.
- Install reports: what broke, what was confusing, on what setup
  (without private details).
- Translations of the article and guides.
