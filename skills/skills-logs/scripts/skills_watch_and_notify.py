#!/usr/bin/env python3
"""skills-logs/scripts/skills_watch_and_notify.py

面向“开箱即用”的 skills 目录监控脚本（增量 / 无变化不发 / 低 token）。

策略：
- 本地做增量：复用 skills_audit.py 的 state.json 做 diff。
- 无变化不发：目录没变化就不输出任何内容（供 cron 的 noOutputNoDelivery 使用）。
- 阈值合并：建议由 cron 频率控制；默认每分钟跑一次即为“每分钟汇总一次”。
- 模型只做异常/需要解释时介入：本脚本不调用模型，只输出结构化变化列表。

输出：
- 有变化：输出若干行纯文本（新增/变更/删除）。
- 无变化：不输出。

依赖：
- 同目录下的 skills_audit.py
- 产生/更新：~/.openclaw/skills-logs/logs.ndjson 与 state.json

用法：
  python3 skills/skills-logs/scripts/skills_watch_and_notify.py \
    --workspace /root/.openclaw/workspace

说明：
- 本脚本“只负责产生消息文本”，真正的发送由 OpenClaw cron 的 delivery 完成。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def run(argv: list[str]) -> tuple[int, str, str]:
    p = subprocess.run(argv, capture_output=True, text=True)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", default="/root/.openclaw/workspace")
    ap.add_argument("--who", default="cron")
    ap.add_argument("--channel", default="local")
    args = ap.parse_args()

    workspace = Path(args.workspace).resolve()
    audit_py = workspace / "skills" / "skills-logs" / "scripts" / "skills_audit.py"

    rc, out, err = run([
        sys.executable,
        str(audit_py),
        "scan",
        "--workspace",
        str(workspace),
        "--who",
        args.who,
        "--channel",
        args.channel,
    ])
    if rc != 0:
        # 失败时也不要刷屏到微信（由 cron 平台/运维自行看日志）
        print(err or out, file=sys.stderr)
        return rc

    # skills_audit.py 最后一行会输出 JSON summary
    try:
        summary = json.loads(out.splitlines()[-1]) if out else {}
    except Exception:
        summary = {}

    added = summary.get("added") or []
    changed = summary.get("changed") or []
    removed = summary.get("removed") or []

    if not (added or changed or removed):
        return 0

    skills_dir = workspace / "skills"
    logs_path = Path("/root/.openclaw/skills-logs/logs.ndjson")

    lines: list[str] = []

    if added:
        # Try to infer a "new time" from the newest mtime under that skill directory.
        for s in added[:50]:
            sdir = skills_dir / s
            new_time = "unknown"
            try:
                if sdir.exists():
                    newest = max((p.stat().st_mtime for p in sdir.rglob("*") if p.is_file()), default=None)
                    if newest is not None:
                        import datetime as dt

                        new_time = dt.datetime.fromtimestamp(newest).isoformat(sep=" ", timespec="seconds")
            except Exception:
                pass

            lines.append(f"发现新增 skills: {s}")
            lines.append(f"- 路径: {sdir}")
            lines.append(f"- 新增时间(推断): {new_time}")

        lines.append(f"- 详细审计日志(本地查看，不自动发送): {logs_path}")

    if changed:
        lines.append("发现 skills 变更: " + ", ".join(changed[:50]))
        lines.append(f"- skills 根目录: {skills_dir}")
        lines.append(f"- 详细审计日志(本地查看，不自动发送): {logs_path}")

    if removed:
        lines.append("发现 skills 删除: " + ", ".join(removed[:50]))
        lines.append(f"- skills 根目录: {skills_dir}")
        lines.append(f"- 详细审计日志(本地查看，不自动发送): {logs_path}")

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
