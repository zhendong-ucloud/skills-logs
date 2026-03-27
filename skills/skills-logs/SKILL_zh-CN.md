---
name: skills-logs
version: 1.0.0
description: 面向 OpenClaw Skills 的安全审计 + 追加写日志 + 变更监控推送。
---

# Skills Logs（skills-logs）

`skills-logs` 是一个偏安全与可观测性的 skill，帮助你更安全地管理 OpenClaw 的 skills，核心包含三项能力：

1）**威胁扫描分析能力（静态）**  
2）**日志记录功能（自动生成并本地保存）**  
3）**Skills 监控与变更提醒（可选推送）**

> 本 skill 只做**静态分析**，不会执行未知 skill 的代码。

---

## 核心能力

### 1）威胁扫描分析能力（网络/危险命令/可疑文件）
通过 `skills_audit.py` 对安装后的 skill 目录做静态扫描，提取风险信号：

- **网络扫描/指标**：从文本中提取 URL/域名，并识别 `curl/wget/requests` 等外联线索
- **危险命令扫描**：`curl|sh`、`wget|bash`、`eval`、动态执行、base64 解码管道等
- **可疑文件/行为扫描**：持久化（cron/systemd 等）、敏感路径访问（`~/.ssh`、`~/.aws`、`/etc` 等）

风险输出：
- `risk.level`：`low | medium | high | extreme`
- `risk.decision`：`allow | allow_with_caution | require_sandbox | deny`
- `risk.risk_signals[]`：证据（文件 + snippet）
- `risk.network.domains[]`：提取到的域名列表

### 2）日志记录功能（Append-only NDJSON）
将每一次检测结果以 NDJSON（每行一个 JSON）追加写入本地：

- 日志：`~/.openclaw/skills-logs/logs.ndjson`（append-only）
- 状态：`~/.openclaw/skills-logs/state.json`（用于 diff：新增/变更/删除）

日志结构以 `skills-logs/log-template.json` 为准，关键点：
- 顶层包含 `md5`（skill 目录内 `SKILL.md` 的 MD5，用于完整性提示）
- `observed.install_path` 是安装路径的唯一来源
- **不包含** `source`、`approval` 字段（减少冗余/敏感信息采集范围）

### 3）Skills 监控与变更提醒（可选推送）
对 `workspace/skills` 做周期性监控，发现 **新增/变更/删除** 时生成提醒消息并可推送到企业微信。

- 无变化：不推送
- 有变化：推送一条消息（避免重复与噪音）

组件：
- `skills_watch_and_notify.py`：生成固定模板提醒文本（无变化则无输出）
- `install_cron.sh`：写入（upsert）OpenClaw 应用级定时任务到 `/root/.openclaw/cron/jobs.json`

提醒样式：
- 风险等级使用更直观的图标样式展示：
  - `🟢 低`
  - `🟢 中`
  - `🟡 高`
  - `🔴 极高`
  - `⚪ 未知`

> 推送目标不写死，通过 `CHAT_ID` 参数传入。

---

## 如何启动（启用）skills-logs

默认情况下本 skill **不会常驻后台**。你可以通过以下两种方式“启动/启用”它：

### 推荐方式：直接用对话文字启动（无需敲命令）

在对话框直接说一句：

> “帮我启动 skills-logs，开启每分钟监控 skills，有变更就推送给我。”

你也可以在文字里补充参数（可选）：
- 推送目标（企业微信收件人）：`CHAT_ID=<你的 chatid/userid>`
- 频率：`SCHEDULE="*/5 * * * *"`
- 时区：`TZ=Asia/Shanghai`
- 只预览不落盘：`DRY_RUN=1`

助手会自动为你写入/更新 OpenClaw 应用级定时任务（upsert 到 `/root/.openclaw/cron/jobs.json`）。

### 备用方式：手动命令启动

### 方式 1：手动扫描（首次建议）

1）初始化本地日志/状态文件：

```bash
python3 skills/skills-logs/scripts/skills_audit.py init --workspace /root/.openclaw/workspace
```

2）手动扫描一次：

```bash
python3 skills/skills-logs/scripts/skills_audit.py scan --workspace /root/.openclaw/workspace --who user --channel local
```

会生成/更新：
- `~/.openclaw/skills-logs/logs.ndjson`
- `~/.openclaw/skills-logs/state.json`

### 方式 2：后台监控（生产推荐）

安装 OpenClaw 的应用级定时任务（默认每分钟运行一次）：

### C）安装监控定时任务（可选）

仅落日志/state（不推送）：

```bash
bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

启用推送（企业微信收件人由 `CHAT_ID` 指定）：

```bash
CHAT_ID='zhendong.xie@ucloud.cn' bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

预览（不落盘）：

```bash
DRY_RUN=1 CHAT_ID='zhendong.xie@ucloud.cn' bash skills/skills-logs/scripts/install_cron.sh /root/.openclaw/workspace
```

---

## 注意

- 本技能只做**静态分析**，不要在审计过程中执行任何未知 skill 代码。
- 当风险等级为 `high/extreme` 时，建议要求人工确认或在隔离环境中验证。
