---
name: skills-logs
version: 1.0.0
description: Security audit + append-only NDJSON logging + realtime monitoring for OpenClaw skills.
---

# Skills Logs (skills-logs)

A security-oriented skill to help you manage OpenClaw skills safely, with three core capabilities:

1) **Threat scanning** (static analysis)
2) **Append-only audit logs** (local NDJSON)
3) **Skills monitoring & notifications** (push alerts on changes)

This skill is designed to be **protocol-first**: it audits and records changes without executing skill code.

---

## Core Capabilities

### 1) Threat Scanning / Static Risk Analysis
When scanning an installed skill directory, `skills_audit.py` performs **static inspection** and generates a risk summary.

It focuses on three classes of signals:

- **Network indicators**: URLs/domains, `curl/wget/requests` usage hints
- **Dangerous command indicators**: `curl|sh`, `wget|bash`, `eval`, dynamic exec, base64 decode pipelines
- **Suspicious file indicators**: persistence hooks (cron/systemd), sensitive paths (`~/.ssh`, `~/.aws`, `/etc/...`)

Output fields:
- `risk.level`: `low | medium | high | extreme`
- `risk.decision`: `allow | allow_with_caution | require_sandbox | deny`
- `risk.risk_signals[]`: evidence entries (file + snippet)
- `risk.network.domains[]`: domains extracted from text files

> Note: this is **static analysis only**. It never executes the skill code.

### 2) Audit Logging (Append-only)
All detections are written as **one JSON object per line (NDJSON)** and appended to:

- `~/.openclaw/skills-logs/logs.ndjson`

A small snapshot file is also maintained for diffing:

- `~/.openclaw/skills-logs/state.json`

The record schema is defined by:

- `skills-logs/log-template.json`

Key design points:
- **Append-only**: logs are never rewritten
- **Integrity hint**: `md5` (MD5 of the skill’s `SKILL.md` if present)
- **No extra sensitive fields**: `source` / `approval` are intentionally removed from the schema

### 3) Skills Realtime Monitoring & Push Notifications
For better UX, you can run a scheduled monitor that detects:

- Skill **新增/变更/删除** under `workspace/skills`

and pushes a message (e.g., to WeCom) only when changes are detected.

Components:
- `skills_watch_and_notify.py`: generates a human-friendly notification text
- `install_cron.sh`: installs (upserts) an OpenClaw app-level cron job into `/root/.openclaw/cron/jobs.json`

Behavior:
- **No changes → no message**
- **Has changes → push one notification**

Notification style:
- Risk levels are rendered in a more glanceable visual format:
  - `🟢 低`
  - `🟢 中`
  - `🟡 高`
  - `🔴 极高`
  - `⚪ 未知`

---

## How to Start (Enable skills-logs)

There is no daemon by default. You can start it in two ways.

### Recommended: start by chat (no commands)

Just tell the assistant in chat:

> “Start skills-logs. Monitor skills every minute and notify me on changes.”

Optionally include:
- Target chat/user (WeCom): `CHAT_ID=<your chatid/userid>`
- Schedule: `SCHEDULE="*/5 * * * *"`
- Timezone: `TZ=Asia/Shanghai`
- Dry run (preview only): `DRY_RUN=1`

The assistant will install (upsert) the OpenClaw app-level cron job for you.

### Manual: run commands

### Mode 1) Manual scan (recommended for first-time verification)

1. Initialize local files:

```bash
python3 skills/skills-logs/scripts/skills_audit.py init --workspace /root/.openclaw/workspace
```

2. Run a scan once:

```bash
python3 skills/skills-logs/scripts/skills_audit.py scan --workspace /root/.openclaw/workspace --who user --channel local
```

This will create/update:
- `~/.openclaw/skills-logs/logs.ndjson`
- `~/.openclaw/skills-logs/state.json`

### Mode 2) Background monitoring (recommended for production)

Install an OpenClaw app-level cron job (runs every minute by default):

### C) Install monitoring cron (optional)

- **Only record logs/state (no push):**

```bash
bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

- **Enable push notifications:**

```bash
CHAT_ID='zhendong.xie@ucloud.cn' bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

- **Preview the generated jobs.json (do not write):**

```bash
DRY_RUN=1 CHAT_ID='zhendong.xie@ucloud.cn' bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

---

## Files

- `skills/skills-logs/log-template.json` — NDJSON schema template
- `skills/skills-logs/scripts/skills_audit.py` — scanner + logger (logs.ndjson/state.json)
- `skills/skills-logs/scripts/skills_watch_and_notify.py` — notification text generator
- `skills/skills-logs/scripts/install_cron.sh` — cron installer (upsert)

---

## Safety Notes

- Static analysis only: never execute unknown skill code during audit.
- If `risk.level` is `high`/`extreme`, require explicit human review or sandbox.
