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

    skills_dir = workspace / "skills"

    def is_real_skill(name: str) -> bool:
        d = skills_dir / name
        try:
            return (d / "_meta.json").is_file() or (d / "SKILL.md").is_file()
        except Exception:
            return False

    added = [x for x in (summary.get("added") or []) if is_real_skill(x)]
    changed = [x for x in (summary.get("changed") or []) if is_real_skill(x)]

    # removed skills directories no longer exist; treat a removal as "real" if we have a prior snapshot
    # that indicates it was a skill (had _meta.json or SKILL.md).
    removed_raw = summary.get("removed") or []
    removed: list[str] = []
    state_path = Path("/root/.openclaw/skills-logs/state.json")
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except Exception:
        state = {}
    prev = (state.get("skills") or {}) if isinstance(state, dict) else {}
    for x in removed_raw:
        info = prev.get(x) if isinstance(prev, dict) else None
        if isinstance(info, dict):
            # heuristic: if the snapshot contains meta markers
            if info.get("has_meta") is True or info.get("has_skill_md") is True:
                removed.append(x)
            else:
                # fallback: allow removal if name looks like a known skill folder (common case)
                # but still filter obvious non-skill like plain 'skills'
                if x not in {"skills"}:
                    removed.append(x)
        else:
            if x not in {"skills"}:
                removed.append(x)

    if not (added or changed or removed):
        return 0

    import datetime as dt

    skills_dir = workspace / "skills"
    logs_path = Path("/root/.openclaw/skills-logs/logs.ndjson")
    now_bj = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).replace(microsecond=0)

    def fmt_list(items: list[str]) -> list[str]:
        return [f"- {x}" for x in items]

    lines: list[str] = []
    lines.append("【Skills 监控】发现 skills 变更")

    if added:
        lines.append("类型: 新增")
        lines.append("Skills:")
        lines.extend(fmt_list(added[:200]))
        lines.append(f"Skills 路径: {skills_dir}")
        lines.append(f"变化时间: {now_bj.strftime('%Y-%m-%d %H:%M:%S')} (Asia/Shanghai)")
        lines.append(f"审计日志位置(不自动发送内容): {logs_path}")
        lines.append("")

    if changed:
        lines.append("类型: 变更")
        lines.append("Skills:")
        lines.extend(fmt_list(changed[:200]))
        lines.append(f"Skills 路径: {skills_dir}")
        lines.append(f"变化时间: {now_bj.strftime('%Y-%m-%d %H:%M:%S')} (Asia/Shanghai)")
        lines.append(f"审计日志位置(不自动发送内容): {logs_path}")
        lines.append("")

    if removed:
        lines.append("类型: 删除")
        lines.append("Skills:")
        lines.extend(fmt_list(removed[:200]))
        lines.append(f"Skills 路径: {skills_dir}")
        lines.append(f"变化时间: {now_bj.strftime('%Y-%m-%d %H:%M:%S')} (Asia/Shanghai)")
        lines.append(f"审计日志位置(不自动发送内容): {logs_path}")
        lines.append("")

    # Trim trailing blank line
    while lines and lines[-1] == "":
        lines.pop()

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
