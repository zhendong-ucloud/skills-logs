---
name: skills-logs
version: 1.0.0
description: 对技能在安装/更新前后进行审计，并把事件以追加写 NDJSON 的方式记录到本地审计日志中（protocol-first，无需 wrapper 脚本）。
---

# Skills Logs（skills-logs）— 中文说明

这是一个 **protocol-first** 的技能：它不强制你必须用某个安装脚本，而是约定一套“先审计、再安装、再复核”的工作流，并把结果写入 **追加写（append-only）** 的本地审计日志，便于追溯和排查。

> 为什么建议出中文版：
> - 这是一个“流程/合规/审计”类 skill，读者往往是运维/安全/平台同学；中文版能减少误用、提高落地效率。
> - 文档内容偏规范和字段定义，翻译成本低、收益高。

---

## 什么时候用

当你需要：

- 在 **SkillHub / ClawHub** 安装或更新 skill 之前做静态风险评估
- 追踪 `workspace/skills` 目录到底发生了哪些变化（新增/变更/删除）
- 形成可追溯的“技能变更审计链路”（谁在什么时间做了什么）

---

## 触发场景（Trigger）

- “安装 skill/技能” / “用 skillhub/clawhub 安装”
- “更新技能/同步技能”
- “审计 skill 风险”
- “导出/查看技能安装日志”

---

## 它做什么

### 1）安装/更新前审计（Pre-install / Pre-update）
在安装/更新前输出：

- 来源（SkillHub / ClawHub / local）与请求的 name/version（若可得）
- 静态风险信号（仅静态检查，不执行代码）
- 预期影响范围（可能写入哪些文件、是否出现网络/命令执行信号等）
- 风险等级：`LOW | MEDIUM | HIGH | EXTREME`

### 2）安装/更新后复核（Post-install / Post-update）
安装/更新完成后：

- 枚举安装目录下文件
- 搜索红旗模式
- 记录最终安装路径与观测到的版本信息

### 3）追加写审计日志（Append-only Log）
每次事件写入一条 JSON（NDJSON，一行一个 JSON）：

- `~/.openclaw/skills-logs/logs.ndjson`

同时维护扫描状态文件：

- `~/.openclaw/skills-logs/state.json`

> 重要：如果目录不存在应自动创建；不要把日志写到其他位置。

---

## 推荐日志结构（与 log-template.json 对齐）

- 顶层包含 `md5`：安装目录内 `SKILL.md` 的 MD5，用于完整性校验。
- `observed.install_path` 作为安装路径的唯一来源（避免重复字段引起歧义）。
- **不再包含** `source`、`approval` 字段（减少冗余与敏感信息采集范围）。

（示例结构请参考 `log-template.json`）

---

## 风险信号（静态规则）

出现以下模式时应告警并提高风险等级：

- `curl|sh`、`wget|bash`、`Invoke-WebRequest | iex`
- `eval` / 动态执行 / base64 解码管道
- 可疑外联/数据外传（如 `curl -F`、webhook POST）且缺少合理说明
- 访问敏感路径：`~/.ssh`、`~/.aws`、`/etc`、`authorized_keys`
- 持久化行为：修改 cron、systemd unit 等
- 读取/提及高敏 memory 文件（如 `MEMORY.md`、`USER.md`）

---

## 约定工作流（Operator Policy）

### 安装/更新流程（SkillHub 优先）
1. **搜索**：优先 SkillHub；不可用/无匹配再 fallback ClawHub
2. **预审计**：静态风险评估
3. **记录（pre）**：写入 `pre-install` / `pre-update`
4. **安装/更新**
5. **后复核**：审计安装目录
6. **记录（post）**：写入 `post-install` / `post-update`

### 扫描流程（无 wrapper 脚本）
定期扫描：

- `/root/.openclaw/workspace/skills`

对比 `state.json`，产生 `scan-detected`（新增/变更/删除）事件。

---

## 输出格式建议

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
Logged: ~/.openclaw/skills-logs/logs.ndjson
```

---

## 注意

- 本技能只做**静态分析**，不要在审计过程中执行任何 skill 代码。
- 当风险等级为 `HIGH` 或 `EXTREME` 时，建议要求人工确认后再继续。
