---
name: skills-logs
version: 0.1.0
description: Audit skills before/after install/update and keep an append-only NDJSON audit log. Protocol-first (no wrapper scripts): use alongside skillhub/clawhub.
---

# Skills Logs (skills-logs)

Protocol-first skill for **auditing skills** and keeping **append-only logs** of installs/updates.

> This skill intentionally ships **without wrapper scripts**.
> It works by enforcing an operator workflow: **audit first, then install**, and periodically **scan** to detect changes.

## When to Use

Use this skill when:

- You are about to install or update any skill (SkillHub or ClawHub).
- You want a local audit trail of what changed in `workspace/skills`.
- You need a lightweight, repeatable risk summary (red flags + scope) before proceeding.

## Triggers

Use this skill for requests like:

- "安装 skill/技能" / "install skill" / "用 skillhub/clawhub 安装"
- "更新技能" / "sync skills" / "upgrade skill"
- "审计 skill" / "audit skill" / "风险检查"
- "导出/查看技能安装日志" / "skills install log"

## What It Does

### 1) Pre-install / Pre-update Audit
Before installing/updating a skill, produce:

- **Source** (SkillHub / ClawHub / local), requested name, requested version (if known)
- **Risk signals** (static indicators only; no code execution)
- **Expected scope** (files written, network calls, exec usage) inferred from content
- A **risk level**: `LOW | MEDIUM | HIGH | EXTREME`

### 2) Post-install / Post-update Audit
After install/update, audit the installed directory:

- Enumerate files
- Search for red-flag patterns
- Summarize tool/command usage signals
- Record final path + observed version from `SKILL.md`

### 3) Append-only Log
Write one JSON record per event to:

- `~/.openclaw/skills-logs/events.ndjson` (append-only)

If the directory does not exist, create it. Do not write logs anywhere else.

Recommended event schema:

```json
{
  "time": "2026-03-24T09:59:00Z",
  "action": "install|update|remove|scan-detected",
  "store": "skillhub|clawhub|local",
  "skill": "summarize",
  "requested": {"version": "1.0.0"},
  "observed": {"version": "1.0.0", "path": "/root/.openclaw/workspace/skills/summarize"},
  "risk": {"level": "MEDIUM", "findings": ["curl|sh", "writes_outside_workspace"]},
  "operator": {"who": "user|agent|cron", "channel": "wecom"},
  "notes": "short human-readable summary"
}
```

Also keep a small scanner state file for diffs:

- `~/.openclaw/skills-logs/state.json`

## Risk Signals (Static Rules)

Flag (and elevate risk) if the skill contains:

- `curl|sh`, `wget|bash`, `Invoke-WebRequest | iex`
- `eval`, dynamic code execution, base64 decode pipelines
- Explicit data exfil patterns (`curl -F`, webhook posts) without clear reason
- Access to sensitive paths: `~/.ssh`, `~/.aws`, `/etc`, `authorized_keys`
- Attempts at persistence (cron edits, systemd unit changes)
- Reading/mentioning high-sensitivity memory files (`MEMORY.md`, `USER.md`, etc.)

## Required Workflow (Operator Policy)

### Install/Update flow (SkillHub-first)
1. **Search**: try SkillHub first; if unavailable/no match then fallback to ClawHub.
2. **Pre-audit**: static review + risk level + notable signals.
3. **Log (pre)**: append a `pre-install` or `pre-update` event.
4. **Install/Update**: perform the requested action.
5. **Post-audit**: audit the installed directory; confirm observed version/path.
6. **Log (post)**: append a `post-install` or `post-update` event.

### Scan flow (no wrapper scripts)
When you want passive detection, scan:

- `/root/.openclaw/workspace/skills`

Compare against `state.json` and emit `scan-detected` events for added/changed/removed skills.

## Output Format

Always output a compact report:

```
SKILLS LOGS AUDIT
────────────────────────────────
Skill: <name>
Source: <skillhub|clawhub|local>
Observed Version: <x.y.z|unknown>
Path: <...>
Risk Level: <LOW|MEDIUM|HIGH|EXTREME>
Findings:
- <finding>
- <finding>
Decision: <OK|OK WITH CAUTION|DO NOT INSTALL>
Logged: ~/.openclaw/skills-logs/events.ndjson
```

## Notes

- This skill performs **static analysis only**.
- Never execute skill code as part of auditing.
- If risk is `HIGH` or `EXTREME`, require explicit human approval.
