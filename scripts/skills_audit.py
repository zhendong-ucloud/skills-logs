#!/usr/bin/env python3
"""skills_audit.py

Append-only audit logging for OpenClaw workspace skills.

Design goal:
- Reliable across new chat sessions (no reliance on LLM memory)
- No need to wrap skillhub/clawhub commands
- Works by scanning workspace/skills and recording add/change/remove events

Outputs:
- ~/.openclaw/skills-logs/logs.ndjson (append-only)
- ~/.openclaw/skills-logs/state.json (current snapshot)

Usage:
  python3 scripts/skills_audit.py scan --workspace /root/.openclaw/workspace
  python3 scripts/skills_audit.py init --workspace /root/.openclaw/workspace
  python3 scripts/skills_audit.py show-last -n 20

"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import uuid


def iso_utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def run_cmd(argv: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, check=False)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except FileNotFoundError as e:
        return 127, "", str(e)


def safe_read_text(path: Path, max_bytes: int = 512_000) -> str:
    try:
        with path.open("rb") as f:
            data = f.read(max_bytes)
        return data.decode("utf-8", errors="replace")
    except Exception:
        return ""


def sha256_file(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def md5_file(path: Path) -> str | None:
    try:
        h = hashlib.md5()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return None


def list_files(dir_path: Path) -> list[Path]:
    files: list[Path] = []
    for p in dir_path.rglob("*"):
        if p.is_file():
            # Skip VCS + obvious noise
            if "/.git/" in str(p) or p.name in {".DS_Store"}:
                continue
            files.append(p)
    files.sort(key=lambda x: str(x))
    return files


RISK_RULES = [
    ("PIPE_TO_SHELL", "high", ["| sh", "| bash", "curl |", "wget |", "Invoke-WebRequest", "iex"]),
    ("DYNAMIC_EXEC", "high", ["eval(", "eval ", "exec(", "subprocess.Popen", "os.system"]),
    ("BASE64_PIPE", "high", ["base64 -d", "base64 --decode"]),
    ("PERSISTENCE", "high", ["crontab", "systemctl enable", "launchctl", "/etc/systemd", "@reboot"]),
    ("SENSITIVE_PATHS", "high", ["~/.ssh", "authorized_keys", "/etc/ssh", "~/.aws", "id_rsa"]),
    ("NETWORK", "medium", ["http://", "https://", "curl ", "wget ", "requests."] ),
]


def scan_risk(dir_path: Path) -> dict:
    findings = []
    domains: set[str] = set()

    def extract_domains(text: str) -> None:
        # very small heuristic: grab host from https?://host/... (no regex deps)
        for proto in ("http://", "https://"):
            start = 0
            while True:
                i = text.find(proto, start)
                if i == -1:
                    break
                j = i + len(proto)
                k = j
                while k < len(text) and text[k] not in "/\"' \n\r\t)":
                    k += 1
                host = text[j:k]
                if host and len(host) < 200:
                    domains.add(host)
                start = k

    for p in list_files(dir_path):
        # Only scan "likely text" files to avoid huge/binary noise
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".zip", ".tar", ".gz", ".bin"}:
            continue
        if p.stat().st_size > 1_500_000:
            continue
        text = safe_read_text(p)
        if not text:
            continue
        extract_domains(text)
        for rule_id, severity, needles in RISK_RULES:
            for n in needles:
                if n in text:
                    findings.append(
                        {
                            "rule_id": rule_id,
                            "severity": severity,
                            "evidence": {
                                "file": str(p.relative_to(dir_path)),
                                "snippet": n,
                            },
                        }
                    )
                    break

    # Deduplicate findings by (rule_id, file)
    seen = set()
    uniq = []
    for f in findings:
        key = (f["rule_id"], f["evidence"]["file"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(f)

    # Risk level heuristic
    level = "low"
    if any(f["severity"] == "high" for f in uniq):
        level = "high"
    elif any(f["severity"] == "medium" for f in uniq):
        level = "medium"

    return {
        "level": level,
        "risk_signals": uniq[:200],
        "network": {
            "domains": sorted(domains)[:200],
        },
    }


def parse_skill_frontmatter(skill_md: str) -> dict:
    # Minimal YAML frontmatter parser for keys name/version/description only.
    # Avoid dependencies.
    out = {}
    if not skill_md.startswith("---"):
        return out
    parts = skill_md.split("---", 2)
    if len(parts) < 3:
        return out
    fm = parts[1]
    for line in fm.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        v = v.strip().strip('"')
        if k in {"name", "version", "description"}:
            out[k] = v
    return out


def skill_snapshot(skill_dir: Path, workspace_dir: Path) -> dict:
    skill_md = skill_dir / "SKILL.md"
    pkg_json = skill_dir / "package.json"
    meta_json = skill_dir / "_meta.json"

    observed_version = None
    observed_name = skill_dir.name
    desc = None

    if skill_md.exists():
        text = safe_read_text(skill_md)
        fm = parse_skill_frontmatter(text)
        observed_name = fm.get("name") or observed_name
        observed_version = fm.get("version")
        desc = fm.get("description")
    elif pkg_json.exists():
        try:
            pj = json.loads(safe_read_text(pkg_json))
            observed_name = pj.get("name") or observed_name
            observed_version = pj.get("version")
            desc = pj.get("description")
        except Exception:
            pass

    md5_skill_md = md5_file(skill_md) if skill_md.exists() else None

    # A stable content digest: hash of file path + size + sha256(file)
    files = list_files(skill_dir)
    h = hashlib.sha256()
    for f in files:
        rel = str(f.relative_to(skill_dir))
        h.update(rel.encode())
        try:
            st = f.stat()
            h.update(str(st.st_size).encode())
        except Exception:
            h.update(b"0")
        sh = sha256_file(f) or ""
        h.update(sh.encode())
    tree_sha256 = h.hexdigest()

    meta = None
    if meta_json.exists():
        try:
            meta = json.loads(safe_read_text(meta_json))
        except Exception:
            meta = None

    return {
        "slug": skill_dir.name,
        "observed_name": observed_name,
        "observed_version": observed_version or "unknown",
        "description": desc,
        "install_path": str(skill_dir),
        "workspace_dir": str(workspace_dir),
        "md5_skill_md": md5_skill_md,
        "tree_sha256": tree_sha256,
        "meta": meta,
    }


def load_state(state_path: Path) -> dict:
    if not state_path.exists():
        return {"skills": {}}
    try:
        return json.loads(state_path.read_text("utf-8"))
    except Exception:
        return {"skills": {}}


def save_state(state_path: Path, state: dict) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", "utf-8")


def append_log(log_path: Path, rec: dict) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    ap_init = sub.add_parser("init")
    ap_init.add_argument("--workspace", default=str(Path.cwd()))

    ap_scan = sub.add_parser("scan")
    ap_scan.add_argument("--workspace", default=str(Path.cwd()))
    ap_scan.add_argument("--who", default="cron")
    ap_scan.add_argument("--channel", default="local")

    ap_show = sub.add_parser("show-last")
    ap_show.add_argument("-n", type=int, default=20)

    args = ap.parse_args()

    logs_dir = Path.home() / ".openclaw" / "skills-logs"
    log_path = logs_dir / "logs.ndjson"
    state_path = logs_dir / "state.json"

    if args.cmd == "show-last":
        if not log_path.exists():
            print("(no log file)")
            return 0
        lines = log_path.read_text("utf-8").splitlines()
        for line in lines[-args.n :]:
            print(line)
        return 0

    workspace_dir = Path(args.workspace).resolve()
    skills_dir = workspace_dir / "skills"

    if args.cmd == "init":
        logs_dir.mkdir(parents=True, exist_ok=True)
        if not state_path.exists():
            save_state(state_path, {"skills": {}, "created_at": iso_utc_now()})
        if not log_path.exists():
            log_path.write_text("", "utf-8")
        print(f"Initialized logs at {log_path}")
        print(f"Initialized state at {state_path}")
        return 0

    # scan
    prev = load_state(state_path)
    prev_skills = prev.get("skills", {})

    now_skills = {}
    if skills_dir.exists():
        for p in skills_dir.iterdir():
            if not p.is_dir():
                continue
            if p.name.startswith("."):
                continue
            snap = skill_snapshot(p, workspace_dir)
            now_skills[p.name] = snap

    prev_keys = set(prev_skills.keys())
    now_keys = set(now_skills.keys())

    added = sorted(now_keys - prev_keys)
    removed = sorted(prev_keys - now_keys)
    common = sorted(now_keys & prev_keys)

    changed = []
    for k in common:
        if prev_skills[k].get("tree_sha256") != now_skills[k].get("tree_sha256"):
            changed.append(k)

    # tool versions snapshot
    oc_ver = os.environ.get("OPENCLAW_VERSION")
    if not oc_ver:
        rc, out, _ = run_cmd(["openclaw", "--version"])
        oc_ver = out.splitlines()[0] if rc == 0 and out else "unknown"

    sh_rc, sh_out, _ = run_cmd(["skillhub", "--version"])
    skillhub_ver = sh_out.splitlines()[0] if sh_rc == 0 and sh_out else "unknown"
    ch_rc, ch_out, _ = run_cmd(["clawhub", "--version"])
    clawhub_ver = ch_out.splitlines()[0] if ch_rc == 0 and ch_out else "unknown"

    def emit(action: str, slug: str, snap: dict | None, before: dict | None = None):
        rec = {
            "time": iso_utc_now(),
            "log_id": str(uuid.uuid4()),
            "action": action,
            "result": "success",
            "skill": {
                "slug": slug,
                "name": (snap or before or {}).get("observed_name") or slug,
                "version": (snap or before or {}).get("observed_version") or "unknown",
            },
            "source": {
                "store": "unknown",
                "source_url": None,
                "download_url": None,
            },
            "observed": {
                "install_path": (snap or before or {}).get("install_path"),
                "workspace_dir": str(workspace_dir),
                "openclaw_version": oc_ver,
                "skillhub_version": skillhub_ver,
                "clawhub_cli_version": clawhub_ver,
                "platform": platform.platform(),
            },
            "md5": (snap or before or {}).get("md5_skill_md"),
            "diff": {
                "before_tree_sha256": (before or {}).get("tree_sha256"),
                "after_tree_sha256": (snap or {}).get("tree_sha256"),
            },
            "risk": None,
            "operator": {"who": args.who, "channel": args.channel},
        }
        # Add static risk scan for added/changed
        if snap and action in {"scan-added", "scan-changed"}:
            rec["risk"] = scan_risk(Path(snap["install_path"]))
        append_log(log_path, rec)

    for k in added:
        emit("scan-added", k, now_skills[k], None)
    for k in changed:
        emit("scan-changed", k, now_skills[k], prev_skills.get(k))
    for k in removed:
        emit("scan-removed", k, None, prev_skills.get(k))

    # Update state
    new_state = {
        "updated_at": iso_utc_now(),
        "skills": now_skills,
    }
    save_state(state_path, new_state)

    print(
        json.dumps(
            {
                "added": added,
                "changed": changed,
                "removed": removed,
                "log_path": str(log_path),
                "state_path": str(state_path),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
