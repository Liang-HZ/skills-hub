# Skills Hub · 技能库

**你装了一堆 agent 技能。到底哪些真的被触发过?**

Skills Hub 把本机所有 AI agent 技能收进一个本地库,并用真实数字回答这个问题——它读 Claude Code、Codex、OpenCode、zcode、WorkBuddy、WorkBuddy AI、Qoder 各自的本地会话记录,数出每个技能实际被触发了多少次。开关、组合、更新都在同一个本地网页里完成。

[打开在线模拟 →](https://skills.liangai.org) · [English →](README.md)

![Skills Hub 用量分析:每个技能在 Claude Code / Codex / OpenCode / zcode / WorkBuddy 上的真实触发次数,从未触发过的技能一目了然](docs/screenshot.png)

所有技能(带 `SKILL.md` 的文件夹)的唯一真源放在本机的 `library/`,再链接到各个 agent 找技能的地方——Claude Code(`~/.claude/skills`)、Codex(`~/.codex/skills`)、OpenCode(全局 `~/.config/opencode/skills`,项目级 `.opencode/skills`)、DeepSeek Harness(`~/.dsh/skills`)、通用 Agents(`~/.agents/skills`)、zcode(`~/.zcode/skills`)、WorkBuddy(`~/.workbuddy/skills`)、WorkBuddy AI(`~/.workbuddy-ai/skills`)、Qoder(`~/.qoder/skills`)、Qoder CN(`~/.qoder-cn/skills`)、Antigravity(全局 `~/.gemini/config/skills`,项目级 `.agent/skills`),或任意项目目录(`<项目>/.claude/skills` 等)。本机没有的那几族不会露出来占版面。按项目开关时会自动维护 `<git-common-dir>/info/exclude` 里的受管标记块(兼容 git worktree 与 monorepo 子目录,绝不触碰项目自身的 `.gitignore`),保持 `git status` 干净。改一处、处处生效;关掉开关只是摘链接,技能永远安全地留在库里。

- **真实触发次数,不是估算**——每个技能今天/近7天/近30天/累计的用量,可按 agent 拆分,直接读各 agent 自己的本地记录。从没用过的技能会自己沉到列表底部。
- **健康建议**——点名僵尸技能(处处启用、从不触发)、值得升全局的多项目技能,并粗估这些常驻注入的技能描述每个会话花掉你多少上下文 token。
- **私有仓库备份 · 多机同步**——技能库本身就是 git 仓库、每次改动自动提交;绑定你自己的私有仓库后,一键拉取另一台电脑的改动并推送这边的。
- **一个库,喂所有 agent**——Claude Code、Codex、OpenCode、DeepSeek Harness、zcode、WorkBuddy、WorkBuddy AI、Qoder / Qoder CN、Antigravity,或任何会读技能目录的工具;全局或按项目都行。
- **单文件,无需 npm/pip 安装**--只需 Python 3.9+ 和 Git。一个文件,一条命令。未安装 Git 时会显示安装引导。
- **纯本地**——只监听 `127.0.0.1:7799`,不上传任何数据,所有数据源只读不改。
- **步步可回退**——每次变更自动进本地 git 历史;删除只进回收站,从不真删。
- **跨平台 + 中英双语界面**——macOS / Linux 用软链接;Windows 依次尝试 symlink → junction → 副本;自动按浏览器语言切换。

## 快速开始

```bash
git clone https://github.com/Liang-HZ/skills-hub.git
cd skills-hub
python3 webui.py          # 自动打开 http://127.0.0.1:7799
```

Windows:双击 `start-windows.bat`(或 `py webui.py`)——它会自动探测 `py`/`python`,并提供可选的登录自启(随时可用 `py webui.py --uninstall-autostart` 撤销)。
可选桌面窗口:`pip install pywebview && python3 desktop.py`。

页面三句话就能看懂:

1. 所有技能都保存在这台电脑的技能库里,删不丢、改全生效。
2. 每个技能下面一排开关,拨绿 = 在那里能用(Claude 全局 / Codex 全局 / 某个项目)。
3. 不点带"联网"字样的按钮,它绝不碰网络。

## 功能

| 标签页 | 用来做什么 |
|-------|-----------|
| 技能 | 新建、编辑、导入、收编本机散装技能(支持系统目录选择框或手动填路径);控制每个技能在哪里启用,卡片视图看说明、矩阵视图一行一个技能一列一个放置点核对全局;「完整性检查」报 frontmatter 缺失/死链/未记录的本地手改——只报结构事实 |
| 组合 | 把常一起用的技能存成一组,一键整组开关 |
| 使用情况 | 每个地方(全局/各项目)各自开了什么,一键清理失效项目 |
| 用量分析 | 按引用数、按真实触发次数排行,可切今天 / 近7天 / 近30天 / 累计;「健康建议」点名僵尸技能、升全局候选与上下文税 |
| 网上来源 | 把第三方技能仓库克隆进隔离区,挑着引入快照,手动跟进更新 |
| 设置 | 行为选项;tag 版本化的软件更新;私有仓库备份 · 多机同步 |

### 用量统计:数字从哪来

两个互相独立的口径,全部在本地算出——不上传任何东西,所有数据源都只读不改:

- **引用数** —— 这个技能当前在多少处是开着的(全局 + 各项目)。由开关状态实时算出,不额外存储。
- **触发次数** —— 技能真正被调用了多少次。增量扫描各 agent 自己写的本地会话记录,聚合进 `.state/usage.sqlite3`(Python 标准库 `sqlite3`,零新增依赖)。各家信号可靠度不同,所以把来源摊开写清楚,而不是混成一个数:

| Agent | 数据源 | 信号 |
|-------|-------|------|
| Claude Code | `~/.claude/projects/**/*.jsonl`(CLI 与桌面 App 同一存储) | 精确 —— 每次调用都有一条结构化 `Skill` 工具记录,按调用 id 去重,resume/fork 复制历史不会重复计数 |
| OpenCode | `opencode.db`(XDG 路径,`$XDG_DATA_HOME` → `~/.local/share/opencode`) | 精确 —— 官方内置 `skill` 工具调用 |
| zcode | `~/.zcode/cli/db/db.sqlite`(`ZCODE_HOME`/`ZCODE_DB_PATH` 可搬) | 精确 —— 表结构与 OpenCode 同源(`session`/`message`/`part`),共用同一个扫描器;工具名是 `Skill`、技能名在 `state.input.skill`。`error` 结尾的调用(多半是 `Skill not found`)不计数 |
| WorkBuddy | `~/.workbuddy/projects/**/*.jsonl`(`WORKBUDDY_HOME`/`WORKBUDDY_PROJECTS_DIR` 可搬) | 精确 —— 每次调用一条 `function_call`(`name` 为 `Skill`,`arguments` 是 JSON **字符串**),按 `(sessionId, callId)` 去重:它的 callId 有 `Skill_0` 这种按会话计数的写法,跨会话会重名 |
| WorkBuddy AI | `~/.workbuddy-ai/projects/**/*.jsonl`(`WORKBUDDY_AI_HOME`/`WORKBUDDY_AI_PROJECTS_DIR` 可搬) | 精确 —— 国际版桌面端,行形状与去重方式同 WorkBuddy(去重键前缀为 `workbuddy_ai:`) |
| Qoder / Qoder CN | `~/.qoder/projects/**/*.jsonl` 与 `~/.qoder-cn/projects/**/*.jsonl`(`QODER_PROJECTS_DIR` 可搬) | 精确 —— 与 Claude Code 同构的结构化 `Skill` `tool_use` 记录,按 `qoder:<id>` 去重 |
| Codex | `~/.codex/sessions/**/*.jsonl`(CLI 与 Codex App 同一存储) | **与 Codex App 的 "runs" 同口径** —— 数「命令读了该技能 SKILL.md 或跑了它 scripts/ 脚本」的轮数,同一轮只算一次。实测与 App 对齐度 93%–100%;我们扫全部历史,App 只从功能上线(2026-05)起记,老技能这边数字会更大 |
| Cursor | —— | 暂不支持:它的本地存储是社区逆向出来的、官方不公开的 `state.vscdb` 格式,版本升级可能导致统计静默失效 |

扫描是增量的(日志文件按字节偏移、sqlite 类的按 rowid 高水位),不会重复计数,也不会把没写完的半条记录当脏数据。首次要扫一遍已有历史,可能要几秒;之后基本秒开。

### 第三方技能的主权模型

第三方仓库克隆到 `vendor/<源>/`——一个**永不直接生效**的惰性收件箱。引入 = 把当时的内容复制成快照进库。更新是**两次独立授权**:

1. **检查**——此时才 `git fetch`。页面列出新提交、哪些已引入技能的哪些文件变了,并签发一枚绑定"该来源 + 该目标提交"的一次性短期令牌。
2. **更新**——消费令牌,只快进到你刚看过的那个提交,不会背着你重新解析"最新版"。

管理器发起的所有 git 命令都使用独立空 `core.hooksPath`,任何仓库或全局 git hook 都无法把管理动作变成代码执行。

### 应用自身更新 · 多机同步

- **软件更新**(设置页):已装版本显示为 git tag(`vX.Y.Z`)。「检查更新」点击才联网;应用更新非破坏——有未提交改动直接拒绝,合并冲突自动回退、一个字不动。合入后管理台原地重启(execv 换掉进程映像,PID 不变,launchd 与计划任务都不会察觉),页面等它回来后自动刷新,不用手敲重启命令。你的技能提交和应用更新永不打架:你的改动都在 `library/`,发行版只改代码。
- **备份 · 多机同步**(设置页):绑定你自己的**私有**仓库,「立即同步」= 拉取另一台电脑的提交 + 推送这边的——同一个库、同一段历史,没有第二份要维护。开关状态每次同步自动快照进仓库,另一台电脑一键恢复。同步只推你的私有远程;开源仓库只拉不推(代码里不存在推它的路径,并有回归测试钉死)。
- 在另一台电脑上,`git clone <你的私有仓库>` **就是**完整安装——应用和你的全部技能都在里面。

### 它刻意不做什么

Skills Hub 是管理器,不是安全扫描器:

- **不判断**技能是否安全,永不执行技能自带的脚本、安装器、示例。
- **不自动下载**任何东西——来源、更新、依赖、模型都不会。所有联网动作都在明确标注"联网"的按钮后面。
- 它把差异和来历摆给你看,决定权在你。**第三方技能启用前请自行阅读。**

全局技能目录(`~/.claude/skills` 这类)被别的工具改成指向别处的软链接、或两个目录族指向同一个真实目录时,技能页顶部会告警并**暂停那一族的开关**——否则拨一处另一处会跟着亮,而管理器无从分辨哪一边才是你要的。恢复成真实目录后刷新即可。

已被外部包锁(`.skill-lock.json`)登记、在 `SKILL.md` 头部带有 `<!-- <tool>-managed ... -->` 托管标记、或已纳入项目自身 Git 版本控制(`git ls-files`)的技能,会自动从"未入库"提示与本地扫描/收编中排除——绝不抢管其他工具的更新,也不会把项目仓库里的受控目录挪走弄脏工作区(对它们使用「导入目录」时会自动改为复制快照而非移动)。

写 API 在后端强制校验(loopback Host + 同源 + JSON Content-Type + 会话 CSRF 令牌),恶意网页无法驱动你的管理器。

## 数据布局

```
library/               你的技能(唯一真源)
library/.origins.json  每个技能的来历(自建/跟随更新/独立副本)
sets/                  组合,一行一个技能名
vendor/                第三方仓库隔离区(永不直接生效)
targets.txt            用过技能的项目目录注册表
attic/trash/           "删除"实际去的地方
web/                   页面本体(index.html 骨架 + app.css + app.js + i18n.js 文案表),启动时拼成单页;设 SKILLS_HUB_DEV=1 时每次请求重拼,改前端不用重启
usage_log.py           触发次数扫描(读各 agent 会话记录,聚合进 .state/)
.state/                本地派生数据(用量统计缓存),已 gitignore,可随时重建
site/                  skills.liangai.org 上的在线模拟板(编译产物,不是手写的)
tools/build_demo.py    把 webui.py 的真实界面编译成那个模拟板(后端换成浏览器内存假数据)
```

技能与组合的每次变更自动提交进本地 git(只提交 `library/` 和 `sets/`),这就是你的撤销路径。想把数据放在代码目录之外:设置 `SKILLS_HUB_ROOT=/你的数据目录`,应用会在那里单独初始化数据仓库,升级时 `git pull` 毫无纠缠。

## 开机自启

macOS(launchd)、Linux(systemd)、Windows(任务计划程序)配置见 [docs/autostart.md](docs/autostart.md)。

## 命令行(macOS/Linux)

`skillctl` 是开关的 bash 等价物:`skillctl list | sets | status | enable <目标> <技能|@组合> | disable | add | new`。

## 测试

```bash
python3 -m unittest discover -s tests
```

回归测试钉死产品边界:无代码执行路径、点击之外无网络、令牌门禁的更新、CSRF 强制校验。

## 许可

[MIT](LICENSE)
