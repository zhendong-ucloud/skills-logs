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

Recommended event schema (NDJSON; one JSON object per line):

Add one integrity field at top-level:
- `md5`: **MD5 of `SKILL.md`** inside the installed skill directory (i.e., `md5(observed.install_path + "/SKILL.md")`).

Do **not** duplicate the path at top-level; use `observed.install_path` as the single source of truth.

```json
{
  "time": "2026-03-24T10:04:00Z",
  "event_id": "b0b7a0c3-0a0c-4bfe-8b8a-3d4cc3c0a9d2",
  "action": "pre-install|post-install|pre-update|post-update|remove|scan-detected",
  "result": "success|fail|skipped",

  "skill": {
    "name": "agent-browser",
    "slug": "agent-browser",
    "version": "0.2.0",
    "owner_id": "kn7dwht9vrea13nnnzsgdjtrhh80ksm3",
    "owner_handle": "vercel-labs"
  },

  "source": {
    "store": "skillhub|clawhub|local|bundled",
    "source_id": "skill_9f82ab",
    "source_url": "https://clawhub.ai/OWNER/agent-browser",
    "download_url": "https://...",
    "integrity": { "sha256": "..." }
  },

  "observed": {
    "install_path": "/root/.openclaw/workspace/skills/agent-browser",
    "workspace_dir": "/root/.openclaw/workspace",
    "openclaw_version": "2026.3.13",
    "skillhub_version": "2026.3.18",
    "clawhub_cli_version": "0.8.0"
  },

  "capabilities": ["browser", "network"],

  "risk": {
    "level": "low|medium|high|extreme",
    "decision": "allow|allow_with_caution|require_sandbox|deny",
    "risk_signals": [
      {
        "rule_id": "NET_DOMAIN",
        "severity": "medium",
        "evidence": {
          "file": "scripts/install.sh",
          "line": 12,
          "snippet": "curl https://api.example.com/..."
        }
      }
    ],
    "dependencies": {
      "added": ["requests==2.31.0"],
      "removed": [],
      "changed": ["urllib3 2.0.2 -> 2.2.1"]
    },
    "network": {
      "domains": ["api.example.com"],
      "ips": [],
      "evidence_files": ["scripts/install.sh"]
    }
  },

  "approval": {
    "required": true,
    "status": "pending|approved|rejected",
    "approver": "admin",
    "time": "2026-03-24T10:05:00Z",
    "note": "reason / constraints"
  },

  "operator": {
    "who": "user|agent|cron",
    "channel": "wecom"
  },

  "command": {
    "argv": ["skillhub", "install", "agent-browser"],
    "exit_code": 0,
    "stdout_tail": "...",
    "stderr_tail": "...",
    "redactions_applied": true
  },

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
