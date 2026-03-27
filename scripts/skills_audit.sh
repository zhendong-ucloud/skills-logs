#!/usr/bin/env bash
set -euo pipefail

WORKSPACE_DIR="${1:-/root/.openclaw/workspace}"
WHO="${WHO:-cron}"
CHANNEL="${CHANNEL:-local}"

python3 "${WORKSPACE_DIR}/scripts/skills_audit.py" scan --workspace "${WORKSPACE_DIR}" --who "${WHO}" --channel "${CHANNEL}"
