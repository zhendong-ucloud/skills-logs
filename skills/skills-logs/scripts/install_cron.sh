#!/usr/bin/env bash
set -euo pipefail

# install_cron.sh (application-level)
#
# Writes an OpenClaw app-level scheduled job definition to:
#   /root/.openclaw/cron/jobs.json
#
# Behavior:
# - Always schedules a scan every minute to append-only log (skills_audit.py scan)
# - Optionally pushes a chat notification when new skills are detected
#   (only if the user provides a chat_id)
#
# Usage:
#   bash install_cron.sh /root/.openclaw/workspace
#   CHAT_ID=wecom:someone@example.com bash install_cron.sh /root/.openclaw/workspace
#
# Notes:
# - If CHAT_ID is empty, job will still run and write logs, but will NOT send chat messages.

WORKSPACE_DIR="${1:-/root/.openclaw/workspace}"
AUDITOR="${WORKSPACE_DIR}/skills/skills-logs/scripts/skills_audit.py"
WATCHER="${WORKSPACE_DIR}/skills/skills-logs/scripts/skills_watch_and_notify.py"

JOBS_DIR="/root/.openclaw/cron"
JOBS_FILE="${JOBS_DIR}/jobs.json"

# Optional: where to send notifications.
# Use a plain WeCom chatid/userid (e.g. zhendong.xie@ucloud.cn) for delivery.to
# If empty, the job will still run and update logs/state, but will NOT send chat messages.
CHAT_ID="${CHAT_ID:-${OPENCLAW_CHAT_ID:-}}"

# Operator identity to store into logs
WHO="${WHO:-cron}"
CHANNEL="${CHANNEL:-local}"

# Job identity
JOB_ID="${JOB_ID:-skills-monitor-every-minute}"
SCHEDULE="${SCHEDULE:-* * * * *}"
TZ="${TZ:-Asia/Shanghai}"
WAKE_MODE="${WAKE_MODE:-schedule}"
DRY_RUN="${DRY_RUN:-0}"

if [[ ! -f "${AUDITOR}" ]]; then
  echo "auditor not found: ${AUDITOR}" >&2
  exit 1
fi

if [[ ! -f "${WATCHER}" ]]; then
  echo "watcher not found: ${WATCHER}" >&2
  echo "Expected: ${WATCHER}" >&2
  exit 1
fi

mkdir -p "${JOBS_DIR}"

# Ensure jobs.json exists and is a JSON object with a jobs array.
if [[ ! -f "${JOBS_FILE}" ]]; then
  cat > "${JOBS_FILE}" <<'JSON'
{
  "version": 1,
  "jobs": []
}
JSON
fi

export JOBS_FILE WORKSPACE_DIR AUDITOR WATCHER WHO CHANNEL JOB_ID SCHEDULE CHAT_ID TZ WAKE_MODE DRY_RUN

python3 - <<'PY'
import json, os
from pathlib import Path

jobs_file = Path(os.environ['JOBS_FILE'])
job_id    = os.environ['JOB_ID']
schedule  = os.environ['SCHEDULE']
tz        = os.environ.get('TZ', 'Asia/Shanghai')
wake_mode = os.environ.get('WAKE_MODE', 'schedule')
workspace = os.environ['WORKSPACE_DIR']
auditor   = os.environ.get('AUDITOR')
watcher   = os.environ['WATCHER']
who       = os.environ.get('WHO','cron')
channel   = os.environ.get('CHANNEL','local')
chat_id   = os.environ.get('CHAT_ID','').strip() or None

# OpenClaw cron/jobs.json schema on this host:
# { "version": 1, "jobs": [ ... ] }

try:
    root = json.loads(jobs_file.read_text('utf-8'))
except Exception:
    root = {"version": 1, "jobs": []}

if not isinstance(root, dict) or "jobs" not in root or not isinstance(root.get("jobs"), list):
    raise SystemExit(f"jobs.json must be an object with a jobs array: {jobs_file}")

data = root["jobs"]

job = {
    "id": job_id,
    "enabled": True,
    "name": "Skills 目录监控(增量/无变化不发)",
    "schedule": {
        "kind": "cron",
        "expr": schedule,
        "tz": tz,
    },
    "sessionTarget": "isolated",
    "wakeMode": wake_mode,
    "payload": {
        "kind": "agentTurn",
        "timeoutSeconds": 60,
        "message": (
            "你是一个定时巡检任务。\n\n"
            "请在本机执行命令：\n"
            f"python3 {workspace}/skills/skills-logs/scripts/skills_watch_and_notify.py --workspace {workspace}\n\n"
            "严格规则：\n"
            "- 如果命令 stdout 为空：不要发送任何消息（直接结束）。\n"
            "- 如果命令 stdout 非空：仅将 stdout 原样发送为企业微信消息（不要添加任何额外文字）。"
        ),
    },
}

# Optional chat delivery
if chat_id:
    job["delivery"] = {
        "mode": "announce",
        "channel": "wecom",
        "to": chat_id,
        "bestEffort": True,
    }
else:
    job["delivery"] = {"mode": "none"}

# Upsert by id
replaced = False
for i, j in enumerate(data):
    if isinstance(j, dict) and j.get('id') == job_id:
        data[i] = job
        replaced = True
        break
if not replaced:
    data.append(job)

root["jobs"] = data

# Dry run support: do not touch jobs.json
if os.environ.get('DRY_RUN', '0') not in ('0','false','False','no','NO'):
    print(json.dumps(root, ensure_ascii=False, indent=2) + "\n")
    print(f"DRY_RUN=1: not writing {jobs_file}")
else:
    jobs_file.write_text(json.dumps(root, ensure_ascii=False, indent=2) + "\n", 'utf-8')
    print(f"OK: {'updated' if replaced else 'added'} job id={job_id}")
    print(f"- jobs.json: {jobs_file}")

print(f"- schedule: {schedule}")
print(f"- tz:       {tz}")
print(f"- wakeMode: {wake_mode}")
print(f"- chat_id:  {chat_id if chat_id else '(disabled)'}")
if not chat_id:
    print("NOTE: set CHAT_ID or OPENCLAW_CHAT_ID to enable chat notifications; otherwise only logs/state are updated")
PY
