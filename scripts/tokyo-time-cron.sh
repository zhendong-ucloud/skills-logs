#!/usr/bin/env bash
set -euo pipefail

# Send Tokyo time (JST) to the configured WeCom direct chat.
# Format: "东京时间 YYYY-MM-DD HH:MM"

CHAT_ID="wecom:zhendong.xie@ucloud.cn"

NOW=$(TZ=Asia/Tokyo date '+%Y-%m-%d %H:%M')
MSG="东京时间 ${NOW}"

openclaw message send --target "${CHAT_ID}" --message "${MSG}"
