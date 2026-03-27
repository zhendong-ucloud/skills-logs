# skills-logs 脚本说明（精简版）

目标：在不执行任何 skill 代码的前提下，对 `workspace/skills` 做**静态审计**，并把结果写入本地 **append-only NDJSON**。

## 输出（固定位置）

- 审计日志（追加写）：`~/.openclaw/skills-logs/logs.ndjson`
- 扫描状态（用于 diff）：`~/.openclaw/skills-logs/state.json`

日志字段以 `skills-logs/log-template.json` 为准。

## 主要脚本

- `skills_audit.py`
  - `init`：初始化 logs/state
  - `scan`：扫描 `workspace/skills`，对比 state，发现新增/变更/删除则追加写一条 `scan-detected`

- `skills_watch_and_notify.py`
  - 面向“监控推送”的消息生成脚本
  - 有变化时输出一段固定模板文本；无变化则不输出（便于 cron 实现“无变化不发”）

- `install_cron.sh`
  - 向 `/root/.openclaw/cron/jobs.json` 写入（upsert）一个 OpenClaw 应用级定时任务
  - 通过环境变量配置：
    - `CHAT_ID`：企业微信收件人（不填则不推送，仅落日志/state）
    - `SCHEDULE`：cron 表达式（默认 `* * * * *`）
    - `TZ`：时区（默认 `Asia/Shanghai`）
    - `WAKE_MODE`：默认 `schedule`（避免补跑导致重复发送）
    - `DRY_RUN=1`：只输出 JSON，不写入 jobs.json

## 常用命令

初始化：

```bash
python3 skills/skills-logs/scripts/skills_audit.py init --workspace /root/.openclaw/workspace
```

手动扫描：

```bash
python3 skills/skills-logs/scripts/skills_audit.py scan --workspace /root/.openclaw/workspace --who cron --channel local
```

安装 cron（不推送，只落日志/state）：

```bash
bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

安装 cron（推送到企业微信收件人）：

```bash
CHAT_ID='zhendong.xie@ucloud.cn' bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

预览（不落盘）：

```bash
DRY_RUN=1 CHAT_ID='zhendong.xie@ucloud.cn' bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```
