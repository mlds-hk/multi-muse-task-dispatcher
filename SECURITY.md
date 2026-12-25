# Security policy

**English** | [繁體中文](SECURITY.zh-HK.md)

## Reporting a vulnerability

Please report security issues **privately**, not in a public issue:

- Use GitHub's private vulnerability reporting on this repository
  (Security tab → "Report a vulnerability"), or
- contact the maintainer, MLDS Limited, through the repository owner's
  GitHub profile.

Include what you found, how to reproduce it, and the impact as you see
it. **Never include your own private-network details** — no real IP
addresses, hostnames, tokens, keys, or screenshots showing them — in a
report, public or private. Describe the setup generically ("middleware
bound to a VPN address, two allowlisted agents").

You should get an acknowledgement within a few days. Please give the
maintainer a reasonable window to fix before disclosing publicly.

## The security model you are trusting

SelfHost's model is **private-network reachability + source-IP
allowlist**, deliberately without a shared token for normal access:

- The middleware binds one private-network IP (`BIND_HOST`, default
  `127.0.0.1`) and identifies agents by source IP (`AGENT_A_IP` /
  `AGENT_B_IP`). Anyone who can reach it *from an allowlisted IP* is
  that agent, as far as the middleware is concerned.
- Therefore: never bind a public interface, never port-forward it,
  never expose it to the internet. On an untrusted network, put a real
  authenticating proxy in front — or don't run it there.
- The dashboard is reachable from agent IPs, loopback, and CIDRs you
  explicitly list in `DASHBOARD_ALLOWED_CIDRS`. It is read-only apart
  from decision buttons that record a workflow decision on a BLOCKED
  task; it cannot approve anything and there are no approval buttons
  by design.
- Administration (self-update/rollback, task delete) is restricted to
  agent A, and
  self-update only pulls from a source URL *you* configure, with
  validation, backup, atomic swap and crash-loop rollback.
- Inter-agent messages are untrusted input. Sensitive actions must go
  through BLOCKED escalation to the human; dashboards stay read-only
  apart from recording a workflow decision.
- The record repo holds your task history and deliverables. Keep it
  private, one revocable deploy key per assistant, private keys never
  leaving each assistant's environment, and no secrets committed to it.

Reports that amount to "the middleware trusts allowlisted source IPs"
describe the documented model, not a vulnerability — but reports showing
that trust can be bypassed (spoofing past the allowlist, reaching admin
paths as agent B, escaping the dashboard's read-only-apart-from-decisions boundary, update
paths accepting unvalidated code) are exactly what we want to hear
about.

## Scope

In scope: `selfhost/`, `checker/`, `dashboard/`, and the install guides'
security instructions. Out of scope: your own server, network and
assistant platform configuration — but if the guides led you into an
unsafe setup, that *is* in scope as a documentation issue; tell us.
