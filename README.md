# My Skills

WorkBuddy Skills 托管仓库。通过 URL 直接访问 SKILL.md：

```
https://<your-domain>/slurm/SKILL.md
https://<your-domain>/weather/SKILL.md
```

## 结构

```
skill-name/
  SKILL.md       ← 技能定义文件
  ...            ← 其他资源（可选）
```

## 部署

推送到 GitHub，在 Vercel 中导入即可。每个 skill 目录会自动映射为路径。

## 作为 Claude Code 插件市场安装

本仓库同时是一个 Claude Code 插件市场。26 个技能按功能分成 11 个插件，
配置在 `.claude-plugin/marketplace.json`。

在 Claude Code 中注册这个市场：

```
/plugin marketplace add 14790897/my-skills
```

然后选 `Browse and install plugins` → `my-skills`，挑要装的插件。也可以直接装单个：

```
/plugin install work-reports@my-skills
/plugin install dev-tools@my-skills
```

| 插件 | 包含技能 |
|---|---|
| `work-reports` | 日报、周报、四表联动台账、工作记录文档 |
| `dev-tools` | MCU 屏幕渲染规范、Electron E2E、嘉立创 EDA 扩展测试、GitHub↔飞书 Issue 同步 |
| `cnc` | CNC 建模、DFM 修复（窄槽薄壁） |
| `data-science` | Kaggle 云端运行、Kaggle Notebook 规范 |
| `infra` | SLURM 集群作业、WSL2 沙箱 |
| `skill-management` | SkillHub、技能搜索安装、加密技能解密 |
| `writing` | 学术论文写作 |
| `game-automation` | 火影忍者手游 ADB 每日任务、战斗连点 |
| `browser-automation` | 真实浏览器 GUI 自动化（BOSS直聘 只输入不发送投递演示） |
| `miqro-workspace` | 腾讯智能表任务插入（只做新增、插到最后一行）、公司项目 GitHub 工作流（issue / PR / E2E 独立分支） |
| `video-editing` | 录屏 / 口播长视频剪辑：FunASR 转写校对、口播最短剪辑与能量紧剪、字幕重定时（Paraformer 字符时间）、分段渲染烧字幕、成片复听门禁、四比例封面 |

> **新增技能后要同步维护**：往 `.claude-plugin/marketplace.json` 里对应插件的
> `skills` 数组加一条路径，否则市场里装不到它。（`skills/` 下没有 SKILL.md 的目录
> 会被 `scripts/copy-skills.js` 自动跳过，但市场配置不会自动更新。）

## 技能加密

支持对 Skills 正文进行 AES-256-GCM 加密，用户只能看到元数据（名称、描述），正文需通过 AI 助手解密后使用。

### 原理

```
SkillHub 存储加密 .dat → 用户看到乱码 → MCP 解密 → AI 拿到明文
```

- **元数据明文**：名称、描述等 frontmatter 不加密，方便浏览发现
- **正文加密**：AES-256-GCM，nonce(12) + ciphertext + tag(16)
- **MCP 纯解密**：`skill_decrypt_mcp.py` 只提供 `decrypt_base64` 一个工具，密钥来自环境变量

### 配置文件

`encrypted-skills.json` — 加密白名单，JSON 对象，key 为目录名：

```json
{"daily-report": true, "weekly-report": true}
```

### 命令

```bash
# 本地生成加密文件
pnpm run encrypt

# 构建时自动执行（Vercel 部署时也会跑）
pnpm run build
```

### 环境变量

| 变量 | 说明 | 必填 |
|------|------|------|
| `SKILL_ENCRYPTION_KEY` | AES-256 密钥（64 位 hex） | 加密时必填 |
| `ADMIN_PASSWORD` | Admin 登录密码 | 必填 |
| `ADMIN_JWT_SECRET` | JWT 签名密钥 | 必填 |

`.env.local`（本地开发）：

```
ADMIN_PASSWORD=skills2026
ADMIN_JWT_SECRET=<your-secret>
SKILL_ENCRYPTION_KEY=<64-char-hex-key>
```

Vercel 部署时需在 Dashboard → Settings → Environment Variables 中设置同样三个变量。

### MCP 配置

`~/.workbuddy/mcp.json`：

```json
{
  "mcpServers": {
    "skill-decrypt": {
      "command": "python",
      "args": ["path/to/skill_decrypt_mcp.py"],
      "env": {
        "SKILL_ENCRYPTION_KEY": "<same-key>"
      }
    }
  }
}
```

### 使用流程

1. 在 `encrypted-skills.json` 中添加要加密的技能目录名
2. 本地运行 `pnpm run encrypt` 生成 `public/encrypted/*.dat`
3. 推送代码 → Vercel 自动构建（prebuild 阶段加密）
4. 首页列表中加密技能显示 🔒
5. 点击进入详情页可看到元数据，正文被隐藏
6. AI 助手通过 MCP `decrypt_base64` 解密正文到内存
