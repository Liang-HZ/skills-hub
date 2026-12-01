#!/usr/bin/env python3
"""skills-hub 可视化管理台 — 纯 Skill 管理器。

启动:  python3 webui.py            (Windows 用 py webui.py;加 --no-open 不自动开浏览器,--port 换端口)
页面:  http://127.0.0.1:7799

设计原则:零理解成本——用户只需要知道"技能住在库里,开关拨绿=在那里能用"。
软链接、真源、挂载这些实现概念不出现在界面上。

产品边界(纯管理器):
  只管理 Skill 的本地存储、来源、组合、启用位置与手动更新。
  不判断 Skill 是否安全,不调用模型审核,不执行 Skill 自带脚本,
  不自动下载任何东西。所有联网动作(下载来源/检查更新/执行更新)
  都只在用户明确点击后发生,且检查与更新是两次独立授权:
  检查产生一枚绑定"来源+目标提交"的一次性短期令牌,更新只能消费该令牌。

主权模型:
  vendor/<源>/   外部仓库的惰性收件箱,怎么更新都不会直接生效
  library/       唯一真源;外部技能在这里是物化快照,不是软链接
  所有对外链接始终指向 library/。
"""
import filecmp
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

# Windows 上用 pythonw.exe 无窗口运行时 sys.stdout/sys.stderr 是 None,任何 print 都会崩;
# 兜底指向 devnull,让常驻后台模式下所有输出安静丢弃而不是把服务打死。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

import usage_log

HUB = Path(os.environ.get("SKILLS_HUB_ROOT") or Path(__file__).resolve().parent)
LIB = HUB / "library"
SETS = HUB / "sets"
VENDOR = HUB / "vendor"
TARGETS_FILE = HUB / "targets.txt"
ORIGINS_FILE = LIB / ".origins.json"
UI_CONF_FILE = HUB / "config" / "ui.json"
NO_HOOKS_DIR = HUB / ".state" / "no-hooks"   # 空目录:管理器发起的 git 一律不跑任何 hook
PORT = 7799
SERVER_PORT = PORT
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
# 技能可放置的目录族:默认全局为 ~/.<kind>/skills、项目级为 <项目>/.<kind>/skills,
# 也可通过 rel / proj_rel 指定异构子路径(如 Antigravity 全局 ~/.gemini/config/skills、项目 .agent/skills)。
# always=True 的族即使本机还没这个目录也一直显示(装了就能用);其余按目录是否存在决定要不要露出,
# 免得没装这些工具的机器上界面被一堆空位置占满。新增一族只要在这里加一行 + 补三条文案
# (pill_<kind> / cc_<kind> / radio_<kind>),前后端其余部分都由 KINDS 驱动。
KIND_META = {
    "claude":       {"icon": "C", "always": True},
    "codex":        {"icon": "X", "always": True},
    "opencode":     {"icon": "O", "always": True, "rel": ".config/opencode/skills", "proj_rel": ".opencode/skills"},
    "dsh":          {"icon": "D", "always": True},
    "agents":       {"icon": "A", "always": False},
    "zcode":        {"icon": "Z", "always": False},
    "workbuddy":    {"icon": "W", "always": False},
    "workbuddy_ai": {"icon": "I", "always": False, "rel": ".workbuddy-ai/skills", "proj_rel": ".workbuddy-ai/skills"},
    "qoder":        {"icon": "Q", "always": False},
    "qoder_cn":     {"icon": "N", "always": False, "rel": ".qoder-cn/skills", "proj_rel": ".qoder-cn/skills"},
    "antigravity":  {"icon": "G", "always": False, "rel": ".gemini/config/skills", "proj_rel": ".agent/skills"},
}
KINDS = tuple(KIND_META)


def kind_rel_root(k: str) -> str:
    return KIND_META.get(k, {}).get("rel") or f".{k}/skills"


def proj_rel_dir(k: str) -> str:
    return KIND_META.get(k, {}).get("proj_rel") or f".{k}/skills"


ROOTS = {k: Path.home() / kind_rel_root(k) for k in KINDS}

# 写 API 的会话令牌:每次启动随机生成,只随页面下发,POST 必须带上(防跨站)
CSRF_TOKEN = secrets.token_hex(16)
# 来源更新的一次性令牌:检查更新时签发,绑定 来源+目标提交,更新时消费
UPDATE_TOKENS = {}
UPDATE_TOKEN_TTL = 600


# ---------- 基础 ----------

def L(b: dict, zh: str, en: str) -> str:
    """按请求携带的界面语言(前端每次 POST 都会带 _lang,见 do_POST)在两句文案间选一句,
    用于 op_* 返回给用户看的 out 文案。两句都在调用处直接写出,便于对照,不搞单独的文案表。"""
    return en if b.get("_lang") == "en" else zh


def sh(args, cwd=None, timeout=300):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)


def git(args, cwd=None, timeout=300):
    """管理器发起的所有 git 都走这里:hooksPath 指向独立空目录,
    仓库/全局/模板里的任何 git hook 都不会被本地管理动作触发。"""
    NO_HOOKS_DIR.mkdir(parents=True, exist_ok=True)
    return sh(["git", "-c", f"core.hooksPath={NO_HOOKS_DIR}", *args], cwd=cwd, timeout=timeout)


def load_json(f: Path, default):
    try:
        return json.loads(f.read_text())
    except (OSError, json.JSONDecodeError):
        return default


def save_json(f: Path, obj):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(obj, ensure_ascii=False, indent=2))


def git_commit(msg):
    global _APP_VERSION_CACHE
    # 只提交技能内容(library/ + sets/),不用 -A:免得把工作区里无关改动裹进自动提交
    git(["add", "library", "sets"], cwd=HUB)
    git(["commit", "-m", f"webui: {msg}"], cwd=HUB)
    # HEAD 已前进(内容提交也算),让「设置」里显示的当前版本号跟着刷新,别停在启动时的旧值
    _APP_VERSION_CACHE = None


def read_link(p: Path):
    """软链接/Windows junction 的目标;不是链接返回 None。"""
    try:
        return os.readlink(p)
    except (OSError, ValueError):
        return None


def dirs_equal(a: Path, b: Path) -> bool:
    cmp = filecmp.dircmp(a, b)
    if cmp.left_only or cmp.right_only or cmp.funny_files:
        return False
    _, mismatch, errors = filecmp.cmpfiles(a, b, cmp.common_files, shallow=False)
    if mismatch or errors:
        return False
    return all(dirs_equal(a / d, b / d) for d in cmp.common_dirs)


def entry_state(p: Path, name: str) -> str:
    link = read_link(p)
    if link is not None:
        if not p.exists():
            return "broken-link"
        return "hub-link" if str(Path(link)).startswith(str(LIB)) else "foreign-link"
    if p.is_dir():
        if (LIB / name).is_dir() and not _externally_owned(p):
            return "copy-synced" if dirs_equal(LIB / name, p) else "copy-diverged"
        return "local-dir"
    return "absent"


def parse_desc(text: str) -> str:
    """从 SKILL.md 头部抽 description,支持 YAML 折叠写法(description: >- 后跟缩进行)。"""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for i, l in enumerate(lines[1:], 1):
            if l.strip() == "---":
                lines = lines[1:i]
                break
    for i, line in enumerate(lines):
        if line.startswith("description:"):
            val = line[len("description:"):].strip().strip("\"'")
            if val in (">", ">-", ">+", "|", "|-", "|+"):
                block = []
                for cont in lines[i + 1:]:
                    if cont[:1] in (" ", "\t"):
                        block.append(cont.strip())
                    elif not cont.strip() and block:
                        break  # 折叠块里的空行 = 段落结束,一行摘要够用了
                    elif cont.strip():
                        break
                return " ".join(block)
            return val
    return ""


def desc_of(name: str) -> str:
    try:
        return parse_desc((LIB / name / "SKILL.md").read_text())
    except OSError:
        return ""


def skill_times(d: Path):
    """(创建时间, 更新时间) epoch 秒。创建时间优先用文件系统 birthtime(macOS/BSD 有,
    Linux 多数没有则回落 ctime);更新时间取技能目录自身 mtime 与 SKILL.md mtime 的较大值
    —— 目录 mtime 捕获增删文件,SKILL.md mtime 捕获页面里改内容,两者取大即"最后一次动过"。"""
    try:
        st = d.stat()
    except OSError:
        return None, None
    created = getattr(st, "st_birthtime", None) or st.st_ctime
    updated = st.st_mtime
    try:
        updated = max(updated, (d / "SKILL.md").stat().st_mtime)
    except OSError:
        pass
    return created, updated


def open_in_file_manager(p: Path):
    if sys.platform == "darwin":
        sh(["open", str(p)])
    elif os.name == "nt":
        os.startfile(str(p))  # noqa: 仅 Windows
    else:
        sh(["xdg-open", str(p)])


# ---------- 链接与放置(原 skillctl 的核心操作,纯 Python 跨平台实现) ----------

def kind_aliases() -> dict:
    """哪些全局目录族的根(~/.<kind>/skills 或多层子路径)其实指向了别处。

    两种情形都算:①根(或其上层工具目录)被软链接到自家工具根目录之外(别的工具把它接管了);
    ②两族解析到同一个真实目录。
    2026-09-02 实例:Mirasim 把 ~/.claude/skills 和 ~/.agents/skills 都改成指向 ~/.mirasim/skills 的
    软链接,于是页面上拨 Claude 的开关 Agents 也跟着亮、反之亦然——链接其实落进了同一个目录。
    返回 {kind: {"resolved": 真实路径, "same_as": [与之同目录的其他族]}};正常机器上是空 dict。"""
    real = {k: os.path.realpath(ROOTS[k]) for k in KINDS if ROOTS[k].is_dir()}
    out = {}
    for k, r in real.items():
        same = sorted(o for o, r2 in real.items() if o != k and r2 == r)
        rel_parts = Path(kind_rel_root(k)).parts
        base_home = os.path.realpath(ROOTS[k].parents[len(rel_parts) - 1])
        tool_home = os.path.join(base_home, rel_parts[0])
        outside = not r.startswith(tool_home + os.sep)
        if same or outside:
            out[k] = {"resolved": r, "same_as": same}
    return out


def resolve_place(target: str) -> Path:
    if target in KINDS:
        return ROOTS[target]
    proj, _, kind = target.partition("::")
    return Path(proj).expanduser() / proj_rel_dir(kind or "claude")


def make_link(entry: Path, src: Path) -> str:
    """优先软链接;Windows 无权限时退到 junction;再不行退到副本(如实告知)。"""
    try:
        os.symlink(src, entry, target_is_directory=True)
        return "已链接"
    except OSError:
        if os.name == "nt":
            r = sh(["cmd", "/c", "mklink", "/J", str(entry), str(src)])
            if r.returncode == 0:
                return "已链接"
        shutil.copytree(src, entry)
        return "已复制(此系统不支持链接,库里改动后需重新开启一次来同步)"


def remove_entry(p: Path):
    if read_link(p) is not None:
        try:
            p.unlink()
        except OSError:
            os.rmdir(p)   # Windows junction 用 rmdir 摘除,不碰目标内容
    elif p.is_dir():
        shutil.rmtree(p)


def expand_names(names, lang="zh") -> list:
    out = []
    for n in names:
        if n.startswith("@"):
            f = SETS / f"{n[1:]}.txt"
            if not f.exists():
                raise ValueError(L({"_lang": lang}, f"没有组合「{n[1:]}」", f'No set named "{n[1:]}"'))
            out += [l.strip() for l in f.read_text().splitlines()
                    if l.strip() and not l.strip().startswith("#")]
        else:
            out.append(n)
    for n in out:
        if not (LIB / n).is_dir():
            raise ValueError(L({"_lang": lang}, f"库里没有技能「{n}」", f'No skill "{n}" in the library'))
    return out


def links_enable(target: str, names, lang="zh") -> dict:
    try:
        skills = expand_names(names, lang)
    except ValueError as e:
        return {"ok": False, "out": str(e)}
    dest = resolve_place(target)
    dest.mkdir(parents=True, exist_ok=True)
    register_target(target)
    done, skipped = [], []
    for s in skills:
        e = dest / s
        st = entry_state(e, s)
        if st in ("hub-link", "broken-link", "copy-synced"):
            remove_entry(e)
        elif st != "absent":
            skipped.append(f"{s}({st}," + L({"_lang": lang}, "非本库管理,请先手动处理", "not managed by this library, handle it manually first") + ")")
            continue
        make_link(e, LIB / s)
        done.append(s)
    if target not in KINDS:
        sync_project_git_exclude(target.partition("::")[0])
    out = L({"_lang": lang}, f"已开启 {len(done)} 个", f"Enabled {len(done)}") if done else L({"_lang": lang}, "没有开启任何技能", "No skills were enabled")
    if skipped:
        out += L({"_lang": lang}, ";跳过: ", "; skipped: ") + ", ".join(skipped)
    return {"ok": bool(done) or not skipped, "out": out}


def links_disable(target: str, names, lang="zh") -> dict:
    try:
        skills = expand_names(names, lang)
    except ValueError as e:
        return {"ok": False, "out": str(e)}
    dest = resolve_place(target)
    done, refused = [], []
    for s in skills:
        e = dest / s
        st = entry_state(e, s)
        if st in ("hub-link", "broken-link", "copy-synced"):
            remove_entry(e)
            done.append(s)
        elif st == "absent":
            done.append(s)
        else:
            refused.append(f"{s}({st}:" + L({"_lang": lang}, "有本地改动或非本库管理,请手动处理", "has local changes or isn't managed by this library, handle it manually") + ")")
    if target not in KINDS:
        sync_project_git_exclude(target.partition("::")[0])
    out = L({"_lang": lang}, f"已关闭 {len(done)} 个", f"Disabled {len(done)}") if done else L({"_lang": lang}, "没有关闭任何技能", "No skills were disabled")
    if refused:
        out += L({"_lang": lang}, ";拒绝: ", "; refused: ") + ", ".join(refused)
    return {"ok": not refused, "out": out}


# ---------- 项目注册表与 Git 零污染排除 ----------

def _git_repo_of(dir_path: Path):
    """返回 dir_path 所在 Git 仓库的 (worktree_top, common_git_dir),不在 Git 仓库内则返回 None。
    纯文件系统解析(兼容 git worktree 的 .git 文件与 commondir),无需起子进程,也不触碰 .gitignore。"""
    try:
        d = dir_path.expanduser().resolve()
    except OSError:
        return None
    while True:
        g = d / ".git"
        try:
            if g.is_dir():
                return d, g
            if g.is_file():
                first = g.read_text(errors="ignore").splitlines()[0].strip() if g.stat().st_size else ""
                if first.startswith("gitdir:"):
                    raw = first[len("gitdir:"):].strip()
                    own = Path(raw) if Path(raw).is_absolute() else (d / raw).resolve()
                    common = own
                    cd = own / "commondir"
                    if cd.is_file():
                        c_raw = cd.read_text(errors="ignore").strip()
                        if c_raw:
                            common = Path(c_raw) if Path(c_raw).is_absolute() else (own / c_raw).resolve()
                    return d, common
        except OSError:
            pass
        if d.parent == d:
            return None
        d = d.parent


_EXCLUDE_END = "# <<< skills-hub <<<"


def _exclude_begin(proj: Path) -> str:
    return f"# >>> skills-hub: managed skills in {proj.as_posix()} >>>"


def sync_project_git_exclude(proj_dir) -> None:
    """把本库在项目内放置的技能路径维护进 <common_git>/info/exclude 的独立标记块,
    绝不修改项目自身的 .gitignore,确保 git status 零脏文件;全部关闭后自动移除标记块。"""
    proj = Path(proj_dir).expanduser().resolve()
    repo = _git_repo_of(proj)
    if not repo:
        return
    top, common = repo
    try:
        rel_proj = proj.relative_to(top)
    except ValueError:
        return
    managed = set()
    if proj.is_dir():
        for k in KINDS:
            rel_k = Path(proj_rel_dir(k))
            d = proj / rel_k
            if not d.is_dir():
                continue
            try:
                entries = sorted(d.iterdir())
            except OSError:
                continue
            for e in entries:
                if e.name.startswith("."):
                    continue
                if entry_state(e, e.name) in ("hub-link", "copy-synced", "copy-diverged", "broken-link"):
                    rel_e = (rel_proj / rel_k / e.name) if str(rel_proj) != "." else (rel_k / e.name)
                    # 不加末尾斜杠:Git 里目录软链接是 mode 120000,带末尾斜杠不会匹配软链接;
                    # 同时转义 gitignore 通配元字符(\ * ? [ ])与末尾空格,保证 [locale] 等路由目录精确生效。
                    escaped = re.sub(r"([\\*?\[\]])", r"\\\1", rel_e.as_posix())
                    if escaped.endswith(" "):
                        escaped = escaped[:-1] + "\\ "
                    managed.add("/" + escaped)
    excl = common / "info" / "exclude"
    begin = _exclude_begin(proj)
    old_text = ""
    if excl.is_file():
        try:
            old_text = excl.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
    elif not managed:
        return
    kept_lines = []
    skipping = False
    for line in old_text.splitlines():
        if line.strip() == begin:
            skipping = True
            continue
        if skipping:
            if line.strip() == _EXCLUDE_END:
                skipping = False
            continue
        kept_lines.append(line)
    while kept_lines and kept_lines[-1] == "":
        kept_lines.pop()
    if managed:
        if kept_lines:
            kept_lines.append("")
        kept_lines.append(begin)
        kept_lines.extend(sorted(managed))
        kept_lines.append(_EXCLUDE_END)
    new_text = ("\n".join(kept_lines) + "\n") if kept_lines else ""
    if new_text != old_text:
        try:
            excl.parent.mkdir(parents=True, exist_ok=True)
            excl.write_text(new_text, encoding="utf-8")
        except OSError:
            pass


def ui_conf():
    return load_json(UI_CONF_FILE, {"clean_empty_dirs": True})


def read_targets():
    if not TARGETS_FILE.exists():
        return []
    return [l.strip() for l in TARGETS_FILE.read_text().splitlines() if l.strip()]


def register_target(target: str):
    if target in KINDS:
        return
    p = str(Path(target.partition("::")[0]).expanduser().resolve())
    ts = read_targets()
    if p not in ts:
        ts.append(p)
        TARGETS_FILE.write_text("\n".join(ts) + "\n")


def _resolve_safe(p: Path) -> Path:
    try:
        return p.resolve()
    except OSError:
        return p


def clean_targets():
    kept, removed = [], []
    for t in read_targets():
        alive = False
        for kind in KINDS:
            d = Path(t) / proj_rel_dir(kind)
            if not d.is_dir():
                continue
            try:
                entries = list(d.iterdir())
            except OSError:
                continue
            for e in entries:
                if e.name.startswith("."):
                    continue
                st = entry_state(e, e.name)
                if st in ("hub-link", "copy-synced", "copy-diverged", "broken-link") or (
                    st == "local-dir" and adoptable(e)
                ):
                    alive = True
                    break
            if alive:
                break
        if not alive:
            sync_project_git_exclude(t)
        (kept if alive else removed).append(t)
    TARGETS_FILE.write_text("\n".join(kept) + ("\n" if kept else ""))
    return removed


def cleanup_target_dirs(target: str):
    """从项目移除技能后:skills 目录空了就删掉,上层空目录也逐级删(直至项目根为止)。
    只作用于项目目录,永不碰全局家目录。"""
    if target in KINDS:
        return
    proj, _, kind = target.partition("::")
    proj = str(Path(proj).expanduser().resolve())
    rel = Path(proj_rel_dir(kind or "claude"))
    cur = Path(proj) / rel
    try:
        for _ in range(len(rel.parts)):
            if cur.is_dir() and not any(cur.iterdir()):
                cur.rmdir()
                cur = cur.parent
            else:
                break
    except OSError:
        pass
    sync_project_git_exclude(proj)
    if not any((Path(proj) / proj_rel_dir(k)).is_dir() for k in KINDS):
        old_targets = read_targets()
        kept = [t for t in old_targets if t != proj and str(_resolve_safe(Path(t).expanduser())) != proj]
        if len(kept) != len(old_targets):
            TARGETS_FILE.write_text("\n".join(kept) + ("\n" if kept else ""))


# ---------- 来历 ----------

def origins():
    return load_json(ORIGINS_FILE, {})


def set_origin(name, info):
    o = origins()
    if info is None:
        o.pop(name, None)
    else:
        o[name] = info
    save_json(ORIGINS_FILE, o)


# ---------- 软件自身的更新感知 ----------
# 与来源更新同一哲学:页面加载/服务启动不联网,只有点「检查更新」才 fetch;
# 应用更新是非破坏的——工作区不干净直接拒绝,merge 冲突自动 abort 回退。
# 用户的 hub 仓库里混着自己的 library 提交,所以用 merge 而不是 reset/rebase。

_APP_VERSION_CACHE = None


def app_version():
    global _APP_VERSION_CACHE
    if _APP_VERSION_CACHE is None:
        head = git(["log", "-1", "--format=%h %ad", "--date=short"], cwd=HUB)
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=HUB)
        origin = git(["remote", "get-url", "origin"], cwd=HUB)
        # 已安装的发行版本 = HEAD 能回溯到的最近一个 tag(vX.Y.Z)。
        # 用户自己的技能提交叠在 tag 之上,不影响这个读数——版本号只描述应用代码。
        tag = git(["describe", "--tags", "--abbrev=0"], cwd=HUB)
        _APP_VERSION_CACHE = {
            "head": head.stdout.strip() if head.returncode == 0 else "",
            "branch": branch.stdout.strip() if branch.returncode == 0 else "",
            "origin": origin.stdout.strip() if origin.returncode == 0 else "",
            "tag": tag.stdout.strip() if tag.returncode == 0 else "",
        }
    return _APP_VERSION_CACHE


def op_update_check(b):
    v = app_version()
    if not v["origin"]:
        return {"ok": False, "out": L(b,
            "没有配置更新源。用 git clone 安装的不会这样;如果是手动下载的,进入目录执行:git remote add origin <skills-hub 仓库地址>",
            "No update source configured. Installs via git clone have one; if you downloaded manually, run: git remote add origin <skills-hub repo URL> in the hub directory")}
    branch = v["branch"] or "main"
    r = git(["fetch", "--tags", "origin", branch], cwd=HUB, timeout=120)
    if r.returncode != 0:
        return {"ok": False, "out": L(b, f"联网获取失败:{(r.stderr or '').strip()[:200]}",
                                       f"Fetch failed: {(r.stderr or '').strip()[:200]}")}
    log = git(["log", "--oneline", f"HEAD..origin/{branch}"], cwd=HUB)
    commits = [l for l in log.stdout.splitlines() if l.strip()]
    # 这次更新会带来的发行版本号(远端分支最近的 tag);和本机相同就不是新版本
    latest_r = git(["describe", "--tags", "--abbrev=0", f"origin/{branch}"], cwd=HUB)
    latest = latest_r.stdout.strip() if latest_r.returncode == 0 else ""
    return {"ok": True, "commits": commits,
            "latest": latest if (commits and latest and latest != v.get("tag")) else ""}


def op_update_apply(b):
    global _APP_VERSION_CACHE
    v = app_version()
    if not v["origin"]:
        return {"ok": False, "out": L(b, "没有配置更新源", "No update source configured")}
    branch = v["branch"] or "main"
    st = git(["status", "--porcelain", "--untracked-files=no"], cwd=HUB)
    if st.stdout.strip():
        return {"ok": False, "out": L(b,
            "工作区有未提交的本地改动,为不破坏它们已拒绝更新。管理器自身的操作都会自动提交,这些改动应是在管理器之外手动做的,请先自行提交或还原。",
            "There are uncommitted local changes; update refused so nothing gets clobbered. The manager commits its own actions automatically, so these were made outside it — commit or revert them first.")}
    r = git(["fetch", "--tags", "origin", branch], cwd=HUB, timeout=120)
    if r.returncode != 0:
        return {"ok": False, "out": L(b, f"联网获取失败:{(r.stderr or '').strip()[:200]}",
                                       f"Fetch failed: {(r.stderr or '').strip()[:200]}")}
    behind = git(["rev-list", "--count", f"HEAD..origin/{branch}"], cwd=HUB).stdout.strip()
    if behind == "0":
        return {"ok": True, "out": L(b, "已经是最新版本", "Already up to date")}
    r = git(["merge", "--no-edit", f"origin/{branch}"], cwd=HUB, timeout=120)
    if r.returncode != 0:
        git(["merge", "--abort"], cwd=HUB)
        return {"ok": False, "out": L(b,
            "上游改动与你本地的提交有冲突,已安全回退,没有改动任何东西。请在终端手动合并:git merge origin/" + branch,
            "Upstream changes conflict with your local commits; safely rolled back, nothing was touched. Merge manually in a terminal: git merge origin/" + branch)}
    _APP_VERSION_CACHE = None
    if _SERVING:
        # 原地重启:同一个 PID 上 execv 自己,launchd / 计划任务都不会察觉;先让这个响应发出去
        threading.Timer(0.8, restart_self).start()
        return {"ok": True, "restarting": True, "out": L(b,
            f"已更新 {behind} 个提交,管理台正在重启…", f"Applied {behind} commit(s); restarting the manager…")}
    return {"ok": True, "out": L(b,
        f"已更新 {behind} 个提交。重启管理台后生效:macOS 执行 launchctl kickstart -k gui/$UID/com.skills-hub.webui;其他平台重新运行 webui.py。",
        f"Applied {behind} commit(s). Restart the manager to take effect: on macOS run launchctl kickstart -k gui/$UID/com.skills-hub.webui; elsewhere rerun webui.py.")}


_SERVING = False   # 只有真正在 serve() 里跑着的进程才允许自我重启,测试/脚本里调用 op_update_apply 不会


def restart_self():
    """用同一套解释器和参数把自己换掉。PID 不变,所以 launchd(KeepAlive)和 Windows 计划任务
    都当它还是原来那个进程;端口在 exec 时随进程句柄一起释放,新进程重新绑定。"""
    try:
        sys.stdout.flush(); sys.stderr.flush()
    except Exception:
        pass
    os.execv(sys.executable, [sys.executable, *sys.argv])


# ---------- 备份 · 多机同步:直接同步 hub 仓库本身 ----------
# 不另造衍生仓库:用户的 hub 本来就是 git 仓库,每次页面操作都自动提交。
# 绑定一个用户自己的私有远程(remote 名固定叫 backup,不占 origin——origin 留给
# 应用自身的更新源),「立即同步」= 拉取对方新提交(非破坏,冲突自动回退)+ 推送本地新提交。
# 开关状态快照进仓库根的 skills-profile.json,另一台电脑一键恢复。

SYNC_REMOTE = "backup"
PROFILE_FILE = HUB / "skills-profile.json"


def sync_remote_url():
    r = git(["remote", "get-url", SYNC_REMOTE], cwd=HUB)
    return r.stdout.strip() if r.returncode == 0 else ""


def op_sync_bind(b):
    lang = b.get("_lang", "zh")
    url = (b.get("url") or "").strip()
    if not url:
        return {"ok": False, "out": L(b, "请填仓库地址", "Please provide a repository URL")}
    branch = app_version()["branch"] or "main"
    if sync_remote_url():
        git(["remote", "set-url", SYNC_REMOTE, url], cwd=HUB)
    else:
        git(["remote", "add", SYNC_REMOTE, url], cwd=HUB)
    r = git(["push", "-u", SYNC_REMOTE, branch], cwd=HUB, timeout=600)
    if r.returncode != 0:
        return {"ok": False, "out": L(b,
            f"首次推送失败:{(r.stderr or '').strip()[:300]}。检查仓库是否已在 GitHub 建好、地址是否正确、本机是否有推送权限。",
            f"Initial push failed: {(r.stderr or '').strip()[:300]}. Check that the repo exists on GitHub, the URL is right, and this machine can push.")}
    return {"ok": True, "out": L(b, "已绑定并完成首次推送。以后点「立即同步」即可。",
                                  "Bound and pushed. From now on just click \"Sync Now\".")}


def op_sync_now(b):
    lang = b.get("_lang", "zh")
    if not sync_remote_url():
        return {"ok": False, "out": L(b, "还没绑定私有仓库,先在上面完成绑定", "No private repo bound yet — bind one above first")}
    branch = app_version()["branch"] or "main"
    # 把当前开关状态快照进仓库,另一台电脑可一键恢复;没变化时 commit 自然空转
    save_json(PROFILE_FILE, api_profile()["profile"])
    git(["add", "skills-profile.json"], cwd=HUB)
    git(["commit", "-m", "webui: 同步开关状态"], cwd=HUB)
    st = git(["status", "--porcelain", "--untracked-files=no"], cwd=HUB)
    if st.stdout.strip():
        return {"ok": False, "out": L(b,
            "工作区有未提交的本地改动,为不破坏它们已暂停同步。管理器自身的操作都会自动提交,这些应是在管理器之外手动做的,请先自行提交或还原。",
            "There are uncommitted local changes; sync paused so nothing gets clobbered. Commit or revert them first.")}
    r = git(["fetch", SYNC_REMOTE, branch], cwd=HUB, timeout=300)
    if r.returncode != 0:
        return {"ok": False, "out": L(b, f"联网获取失败:{(r.stderr or '').strip()[:200]}",
                                       f"Fetch failed: {(r.stderr or '').strip()[:200]}")}
    behind = int(git(["rev-list", "--count", f"HEAD..{SYNC_REMOTE}/{branch}"], cwd=HUB).stdout.strip() or 0)
    if behind:
        r = git(["merge", "--no-edit", f"{SYNC_REMOTE}/{branch}"], cwd=HUB, timeout=120)
        if r.returncode != 0:
            git(["merge", "--abort"], cwd=HUB)
            return {"ok": False, "out": L(b,
                "两台电脑改了同一处,自动合并有冲突,已安全回退、什么都没动。请在终端手动合并:git merge " + f"{SYNC_REMOTE}/{branch}",
                "Both machines changed the same thing; auto-merge conflicted and was safely rolled back — nothing was touched. Merge manually in a terminal: git merge " + f"{SYNC_REMOTE}/{branch}")}
    ahead = int(git(["rev-list", "--count", f"{SYNC_REMOTE}/{branch}..HEAD"], cwd=HUB).stdout.strip() or 0)
    if ahead:
        r = git(["push", SYNC_REMOTE, branch], cwd=HUB, timeout=300)
        if r.returncode != 0:
            return {"ok": False, "out": L(b, f"推送失败:{(r.stderr or '').strip()[:300]}",
                                           f"Push failed: {(r.stderr or '').strip()[:300]}")}
    global _APP_VERSION_CACHE
    _APP_VERSION_CACHE = None
    return {"ok": True, "out": L(b, f"已同步:拉取 {behind} 个提交,推送 {ahead} 个提交",
                                  f"Synced: pulled {behind} commit(s), pushed {ahead} commit(s)")}


def op_profile_restore(b):
    """一键按仓库里的 skills-profile.json 恢复全局开关(只开不关)。"""
    prof = load_json(PROFILE_FILE, None)
    if not isinstance(prof, dict):
        return {"ok": False, "out": L(b, "仓库里还没有开关状态记录(另一台电脑先点一次「立即同步」)",
                                       "No toggle-state record in the repo yet (run \"Sync Now\" once on the other machine first)")}
    return op_profile_apply({**b, "profile": prof})


# ---------- 启用状态 profile(服务于多机同步的开关快照/恢复) ----------
# 导出的目录是一个独立 git 仓库(每个技能一个子目录 + sets/ + skills-profile.json),
# 推到任意 git 托管后,另一台机器用「网上来源」添加该仓库地址即可引入;
# profile 记录全局启用状态,导入时只"开"不"关",项目级路径跨机器无意义,不导。

_ENABLED_STATES = ("hub-link", "copy-synced", "copy-diverged")


def _lib_skill_names():
    if not LIB.is_dir():
        return []
    return [n for n in sorted(os.listdir(LIB))
            if not n.startswith(".") and (LIB / n / "SKILL.md").exists()]


def api_profile():
    on = {}
    for dname in _lib_skill_names():
        kinds = [k for k in KINDS if entry_state(ROOTS[k] / dname, dname) in _ENABLED_STATES]
        if kinds:
            on[dname] = kinds
    return {"ok": True, "profile": {
        "version": 1,
        "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "global": on,
    }}


def op_profile_apply(b):
    lang = b.get("_lang", "zh")
    prof = b.get("profile") or {}
    glob = prof.get("global")
    if not isinstance(glob, dict):
        return {"ok": False, "out": L(b, "profile 格式不对:缺少 global 字段",
                                       "Invalid profile: missing \"global\" field")}
    enabled, missing, failed = 0, [], []
    for name, kinds in glob.items():
        name = str(name)
        if not NAME_RE.match(name) or not (LIB / name).is_dir():
            missing.append(name)
            continue
        for k in kinds if isinstance(kinds, list) else []:
            if k in KINDS:
                r = links_enable(k, [name], lang)
                if r["ok"]:
                    enabled += 1
                else:
                    failed.append(f"{name}@{k}")
    out = L(b, f"已按 profile 打开 {enabled} 处全局开关", f"Enabled {enabled} global toggle(s) from the profile")
    if missing:
        out += L(b, f";{len(missing)} 个技能本库没有,已跳过: ", f"; skipped {len(missing)} skill(s) not in this library: ") + ", ".join(missing[:8])
    if failed:
        out += L(b, ";失败: ", "; failed: ") + ", ".join(failed[:8])
    return {"ok": not failed, "out": out}


# ---------- 完整性检查(结构 lint) ----------
# 只报结构性事实(frontmatter 缺失/死链/本地手改),不做任何内容或安全判断——
# 那是被 2026-07-10 设计明确移除的审核职责,这里不能悄悄加回来。

_MD_LINK_RE = re.compile(r'\[[^\]]*\]\(([^)\s]+)\)')


def parse_frontmatter(text: str):
    """返回 frontmatter 顶层 key->value 的 dict;没有 frontmatter 或没闭合返回 None。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    fm = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fm
        if line[:1] in (" ", "\t"):
            continue   # 嵌套/折叠块的续行,顶层检查用不到
        m = re.match(r'([A-Za-z][\w-]*):\s*(.*)', line)
        if m:
            fm[m.group(1)] = m.group(2).strip().strip("\"'")
    return None


def _dirty_by_skill():
    """library/ 下未经管理器 git 记录的改动,按技能归组。git 不可用时返回空(不报误报)。"""
    r = git(["status", "--porcelain", "--", "library"], cwd=HUB)
    out = {}
    if r.returncode != 0:
        return out
    for line in r.stdout.splitlines():
        p = line[3:].strip().strip('"')
        if " -> " in p:
            p = p.split(" -> ")[-1].strip().strip('"')
        parts = Path(p).parts
        if len(parts) >= 2 and parts[0] == "library" and not parts[1].startswith("."):
            out.setdefault(parts[1], set()).add("/".join(parts[2:]) or parts[1])
    return out


def api_lint():
    issues = []
    dirty = _dirty_by_skill()
    org = origins()
    for dname in sorted(os.listdir(LIB)) if LIB.is_dir() else []:
        d = LIB / dname
        if dname.startswith(".") or not d.is_dir() or not (d / "SKILL.md").exists():
            continue

        def add(kind, detail=""):
            issues.append({"skill": dname, "kind": kind, "detail": detail})

        try:
            text = (d / "SKILL.md").read_text(errors="ignore")
        except OSError:
            text = ""
        fm = parse_frontmatter(text)
        if fm is None:
            add("fm_missing")
        else:
            if not fm.get("name"):
                add("name_missing")
            elif fm["name"] != dname:
                add("name_mismatch", fm["name"])
            desc = parse_desc(text)
            if not desc:
                add("desc_missing")
            elif len(desc) > 1024:
                add("desc_long", str(len(desc)))
        for target in _MD_LINK_RE.findall(text):
            if re.match(r'[A-Za-z][\w+.-]*:', target) or target.startswith("#"):
                continue   # http(s)/mailto 等外部协议、页内锚点
            rel = unquote(target.split("#")[0])
            if not rel:
                continue
            try:
                missing = not (d / rel).exists()
            except OSError:
                missing = True
            if missing:
                add("dead_link", target)
        if dname in dirty:
            files = ", ".join(sorted(dirty[dname])[:5])
            if (org.get(dname) or {}).get("type") == "ref":
                add("dirty_ref", files)
            else:
                add("dirty", files)
    return {"ok": True, "issues": issues}


# ---------- 外部来源(vendor) ----------

def sync_snapshot(name: str, src_dir: Path):
    """把用户确认的新内容原子替换进 library/<name>(物化快照前进)。"""
    dst = LIB / name
    tmp = LIB / f".{name}.new"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src_dir, tmp, ignore=shutil.ignore_patterns(".git", ".DS_Store"))
    if read_link(dst) is not None:
        remove_entry(dst)
    else:
        shutil.rmtree(dst, ignore_errors=True)
    tmp.rename(dst)


def vendor_head(d: Path) -> str:
    """返回最近一次提交的摘要行;不是 git 仓库就返回空串——前端已经用 is_git 单独
    标注"不是 git 仓库",这里不用再塞一句只有中文的说明,免得和界面语言对不上。"""
    r = git(["log", "-1", "--format=%h %ad %s", "--date=short"], cwd=d)
    return r.stdout.strip() if r.returncode == 0 else ""


def vendor_sources():
    out = []
    if not VENDOR.is_dir():
        return out
    imported = {}
    for sk, info in origins().items():
        if info.get("source"):
            imported.setdefault(info["source"], {})[info.get("subpath", "")] = \
                {"name": sk, "type": info["type"]}
    for d in sorted(VENDOR.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        url = git(["remote", "get-url", "origin"], cwd=d).stdout.strip()
        real_d = d.resolve()
        skills = []
        for sm in sorted(d.rglob("SKILL.md")):
            if ".git" in sm.parts or len(sm.relative_to(d).parts) > 5:
                continue
            try:
                if not sm.resolve().is_relative_to(real_d):
                    continue  # 经符号链接跳出了来源仓库目录,来路不明的第三方内容不采信
            except OSError:
                continue
            sub = str(sm.parent.relative_to(d))
            imp = imported.get(d.name, {}).get(sub)
            try:
                desc = parse_desc(sm.read_text())[:90]
            except OSError:
                desc = ""
            skills.append({"subpath": sub, "name": sm.parent.name, "desc": desc,
                           "imported_as": imp["name"] if imp else None,
                           "imported_type": imp["type"] if imp else None})
        out.append({"name": d.name, "url": url, "head": vendor_head(d),
                    "is_git": (d / ".git").exists(), "skills": skills})
    return out


def remote_head(src_dir: Path, lang: str = "zh"):
    git(["fetch", "--quiet", "origin"], cwd=src_dir)
    r = git(["rev-parse", "--abbrev-ref", "origin/HEAD"], cwd=src_dir)
    ref = r.stdout.strip() if r.returncode == 0 else ""
    if not ref:
        for cand in ("origin/main", "origin/master"):
            if git(["rev-parse", cand], cwd=src_dir).returncode == 0:
                ref = cand
                break
    if not ref:
        raise RuntimeError(L({"_lang": lang}, "找不到远端默认分支", "Couldn't determine the remote's default branch"))
    return ref


def issue_update_token(source: str, commit: str) -> str:
    now = time.time()
    for k in [k for k, v in UPDATE_TOKENS.items() if v["exp"] < now]:
        UPDATE_TOKENS.pop(k, None)
    tok = secrets.token_hex(16)
    UPDATE_TOKENS[tok] = {"source": source, "commit": commit, "exp": now + UPDATE_TOKEN_TTL}
    return tok


def affected_skills(d: Path, upto: str):
    """HEAD..<upto> 之间,哪些"跟随更新"的技能有文件变动。"""
    out = []
    for sk, info in origins().items():
        if info.get("source") == d.name and info.get("type") == "ref":
            diff = git(["diff", "--name-only", f"HEAD..{upto}", "--", info["subpath"]],
                       cwd=d).stdout.strip()
            if diff:
                out.append({"skill": sk, "subpath": info["subpath"], "files": diff.splitlines()})
    return out


def source_check(source: str, lang: str = "zh"):
    """第一步授权:用户点了「检查远端更新」才联网 fetch;
    发现新提交时签发绑定 来源+目标提交 的一次性令牌,供第二步消费。"""
    d = VENDOR / source
    if not (d / ".git").exists():
        return {"ref": "", "behind": 0, "commits": "", "affected": [],
                "note": L({"_lang": lang}, "这个来源不是 git 仓库。更新方式:把新内容放进它的目录,再重新引入需要的技能。",
                          "This source isn't a git repo. To update it: put the new content in its folder, then re-import the skills you need.")}
    ref = remote_head(d, lang)
    target = git(["rev-parse", ref], cwd=d).stdout.strip()
    behind = int(git(["rev-list", "--count", f"HEAD..{ref}"], cwd=d).stdout.strip() or 0)
    commits = git(["log", "--format=%h %ad %s", "--date=short", f"HEAD..{ref}"], cwd=d).stdout.strip()
    res = {"ref": ref, "behind": behind, "commits": commits,
           "affected": affected_skills(d, target)}
    if behind:
        res["token"] = issue_update_token(source, target)
        res["target"] = target[:10]
    return res


def source_update(source: str, token: str, lang: str = "zh"):
    """第二步授权:只消费检查时签发的令牌,快进到令牌绑定的那个提交;
    不再联网,也不会自行解析"更新的新版本"。"""
    rec = UPDATE_TOKENS.pop(token or "", None)
    if not rec or rec["source"] != source or rec["exp"] < time.time():
        return {"ok": False, "out": L({"_lang": lang}, "更新令牌无效或已过期。请先点「检查远端更新」,查看差异后再更新。",
                                       "The update token is invalid or expired. Click \"Check remote updates\" first, review the diff, then update.")}
    d = VENDOR / source
    if not (d / ".git").exists():
        return {"ok": False, "out": L({"_lang": lang}, "来源不存在或不是 git 仓库", "Source doesn't exist or isn't a git repo")}
    commit = rec["commit"]
    if git(["cat-file", "-e", f"{commit}^{{commit}}"], cwd=d).returncode != 0:
        return {"ok": False, "out": L({"_lang": lang}, "目标提交不在本地,请重新检查更新。", "Target commit isn't available locally — check for updates again.")}
    affected = affected_skills(d, commit)
    r = git(["merge", "--ff-only", commit], cwd=d)
    if r.returncode != 0:
        return {"ok": False, "out": L({"_lang": lang}, f"合并失败(本地有分叉?): {r.stderr[:300]}", f"Merge failed (local branch diverged?): {r.stderr[:300]}")}
    short = git(["rev-parse", "--short", "HEAD"], cwd=d).stdout.strip()
    for a in affected:
        info = origins().get(a["skill"])
        if not info:
            continue
        sync_snapshot(a["skill"], d / a["subpath"])
        info["commit"] = short
        set_origin(a["skill"], info)
    git_commit(f"更新来源 {source} 到 {short}")
    n = len(affected)
    return {"ok": True, "out": L({"_lang": lang}, f"已更新「{source}」到 {short}" +
            (f",{n} 个跟随更新的技能已同步新快照" if n else ",没有跟随更新的技能受影响"),
            f'Updated "{source}" to {short}' + (f", {n} skill(s) following updates synced to the new snapshot" if n else ", no skills following updates were affected"))}


# ---------- 状态汇总 ----------

def api_state():
    org = origins()
    projects = [t for t in read_targets() if Path(t).exists()]
    stale = [t for t in read_targets() if not Path(t).exists()]
    # 项目级放置点:每个项目下实际存在的技能子目录各算一个
    proj_targets = [{"path": p, "kind": kind, "target": f"{p}::{kind}", "rel": proj_rel_dir(kind)}
                    for p in projects for kind in KINDS
                    if (Path(p) / proj_rel_dir(kind)).is_dir()]
    skills = []
    for dname in sorted(os.listdir(LIB)) if LIB.is_dir() else []:
        d = LIB / dname
        if dname.startswith(".") or not d.is_dir() or not (d / "SKILL.md").exists():
            continue
        places = {k: entry_state(ROOTS[k] / dname, dname) for k in KINDS}
        places["projects"] = {t["target"]: entry_state(
            Path(t["path"]) / proj_rel_dir(t["kind"]) / dname, dname) for t in proj_targets}
        created, updated = skill_times(d)
        skills.append({"name": dname, "desc": desc_of(dname), "origin": org.get(dname),
                       "places": places, "created": created, "updated": updated})
    # warnings 用结构化数据(kind/target/names),不在后端拼中文文案——
    # 拼文案在前端按当前语言(zh/en)做,否则切到英文界面时这些提示还是中文,见 warningsHtml()。
    warnings = []
    divergences = []     # 结构化:每个"独立副本已和库不同"的技能,供前端做可点击入口
    roots = [(k, ROOTS[k]) for k in KINDS] + \
            [(f"{t['path']}::{t['kind']}",
              Path(t["path"]) / proj_rel_dir(t["kind"])) for t in proj_targets]
    for target, root in roots:
        if not root.is_dir():
            continue
        broken, diverged, unmanaged = [], [], []
        for e in sorted(root.iterdir()):
            if e.name.startswith("."):
                continue
            s = entry_state(e, e.name)
            if s == "broken-link":
                broken.append(e.name)
            elif s == "copy-diverged":
                diverged.append(e.name)
            elif s == "local-dir" and adoptable(e):
                unmanaged.append(e.name)
        if broken:
            warnings.append({"kind": "broken", "target": target, "names": broken})
        if diverged:
            warnings.append({"kind": "diverged", "target": target, "names": diverged})
            divergences += [{"name": n, "target": target} for n in diverged]
        if unmanaged:
            warnings.append({"kind": "unmanaged", "target": target, "names": unmanaged})
    for t in stale:
        warnings.append({"kind": "stale", "target": t, "names": []})
    aliases = kind_aliases()
    for k, a in aliases.items():
        # 根目录被别的工具接管/两族同目录:开关会互相串,先告警,op_toggle 也拒绝在这一族上操作
        warnings.append({"kind": "aliased", "target": k, "names": a["same_as"], "path": a["resolved"]})
    sets_raw = {f.stem: f.read_text() for f in sorted(SETS.glob("*.txt"))}
    sets = {k: [l.strip() for l in v.splitlines() if l.strip() and not l.strip().startswith("#")]
            for k, v in sets_raw.items()}
    autostart = False
    if sys.platform == "darwin":
        autostart = "com.skills-hub.webui" in sh(["launchctl", "list"]).stdout
    return {"skills": skills, "projects": projects, "proj_targets": proj_targets,
            # 目录族清单交给前端渲染:哪些一直显示、哪些等本机真有那个目录才显示,前端按 kind_roots 判断
            "kinds": [{"kind": k, **KIND_META[k], "root": f"~/{kind_rel_root(k)}", "proj_rel": proj_rel_dir(k)} for k in KINDS],
            "kind_roots": {k: ROOTS[k].is_dir() for k in KINDS},
            "kind_aliases": aliases,
            "stale_targets": stale, "warnings": warnings, "divergences": divergences,
            "sets": sets, "sets_raw": sets_raw, "sources": vendor_sources(),
            "clean_empty_dirs": ui_conf().get("clean_empty_dirs", True),
            "platform": sys.platform, "autostart": autostart,
            "app_version": app_version(), "sync_remote": sync_remote_url(),
            "has_profile_file": PROFILE_FILE.is_file()}


# ---------- 变更操作 ----------

def op_toggle(b):
    lang = b.get("_lang", "zh")
    alias = kind_aliases().get(b["target"])
    if alias:
        # 这一族的根被软链接到了别处(或与另一族同目录):在这里放链接会同时出现在另一处,
        # 用户看到的就是「拨 Claude 会连带 Agents 亮」。先修目录再操作,不替他猜哪一边才是对的。
        return {"ok": False, "out": L(b,
            f"~/{kind_rel_root(b['target'])} 是指向 {alias['resolved']} 的软链接"
            + (f",与 {'/'.join(alias['same_as'])} 同目录" if alias["same_as"] else "")
            + ",拨开关会串到别处。先把它恢复成真实目录再操作(技能页顶部有说明)",
            f"~/{kind_rel_root(b['target'])} is a symlink to {alias['resolved']}"
            + (f", shared with {'/'.join(alias['same_as'])}" if alias["same_as"] else "")
            + " — toggles would leak elsewhere. Restore it as a real directory first (see the notice on the Skills tab)")}
    if b["on"]:
        r = links_enable(b["target"], [b["skill"]], lang)
    else:
        r = links_disable(b["target"], [b["skill"]], lang)
        if r["ok"] and ui_conf().get("clean_empty_dirs", True):
            cleanup_target_dirs(b["target"])
    return r


def op_set_apply(b):
    lang = b.get("_lang", "zh")
    if b["on"]:
        r = links_enable(b["target"], ["@" + b["set"]], lang)
    else:
        r = links_disable(b["target"], ["@" + b["set"]], lang)
        if r["ok"] and ui_conf().get("clean_empty_dirs", True):
            cleanup_target_dirs(b["target"])
    return r


def op_save_skill(b):
    name = b["name"]
    if not NAME_RE.match(name) or not (LIB / name).is_dir():
        return {"ok": False, "out": L(b, "技能不存在", "Skill not found")}
    info = origins().get(name)
    if info and info.get("type") == "ref":
        return {"ok": False, "out": L(b, "这是跟随上游更新的技能,内容由来源仓库决定,不能在这里改。想自己改就先「转为我的副本」。",
                                       "This skill follows upstream updates — its content is controlled by the source repo and can't be edited here. To edit it, convert it to a standalone copy first.")}
    (LIB / name / "SKILL.md").write_text(b["content"])
    git_commit(f"编辑 {name}")
    return {"ok": True, "out": L(b, f"已保存「{name}」,所有开启的位置即时生效", f'Saved "{name}" — takes effect everywhere it\'s enabled')}


def op_new(b):
    name = b["name"].strip()
    if not NAME_RE.match(name):
        return {"ok": False, "out": L(b, "名字只能用小写字母、数字、连字符", "Name must be lowercase letters, digits, or hyphens")}
    if (LIB / name).exists():
        return {"ok": False, "out": L(b, f"库里已有「{name}」", f'"{name}" already exists in the library')}
    (LIB / name).mkdir(parents=True)
    (LIB / name / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: <一句话:做什么 + 什么时候用(触发词)>\n---\n\n# {name}\n\n<正文>\n")
    set_origin(name, {"type": "own", "created": datetime.now().isoformat(timespec="seconds")})
    git_commit(f"新建 {name}")
    return {"ok": True, "out": L(b, f"已创建「{name}」", f'Created "{name}"')}


def op_delete(b):
    name = b["name"]
    if not NAME_RE.match(name) or not (LIB / name).exists():
        return {"ok": False, "out": L(b, "技能不存在", "Skill not found")}
    info = origins().get(name) or {}
    clean = ui_conf().get("clean_empty_dirs", True)
    for t in list(KINDS) + [f"{p}::{k}" for p in read_targets() for k in KINDS]:
        links_disable(t, [name])
        if clean:
            cleanup_target_dirs(t)
    p = LIB / name
    if read_link(p) is not None:  # 旧版遗留的软链接引用
        remove_entry(p)
        msg = L(b, f"已移除外部引用「{name}」(来源仓库原件未动,可随时重新引入)",
                f'Removed the external reference "{name}" (the source repo is untouched, you can re-import anytime)')
    else:
        trash = HUB / "attic" / "trash" / datetime.now().strftime("%Y%m%d-%H%M%S")
        trash.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(trash / name))
        msg = L(b, (f"已移除「{name}」的快照(进回收站;来源仓库原件未动,可随时重新引入)"
                    if info.get("type") == "ref" else
                    f"已把「{name}」移入回收站(attic/trash,没有真删)"),
                (f'Removed the snapshot of "{name}" (moved to trash; the source repo is untouched, you can re-import anytime)'
                 if info.get("type") == "ref" else
                 f'Moved "{name}" to attic/trash (not permanently deleted)'))
    set_origin(name, None)
    git_commit(f"删除 {name}")
    return {"ok": True, "out": msg}


def _skill_entry_host(p: Path):
    """若 p 是某个标准技能根目录下的条目,返回 (is_global, host_root);否则返回 None。"""
    parent = p.parent
    parent_real = _resolve_safe(parent)
    home = Path.home()
    home_real = _resolve_safe(home)
    for r in ROOTS.values():
        r_real = _resolve_safe(r)
        if parent == r or parent_real == r_real:
            return True, home
    for k in KINDS:
        g = home / kind_rel_root(k)
        g_real = _resolve_safe(g)
        if parent == g or parent_real == g_real:
            return True, home
    for k in KINDS:
        rel_parts = Path(proj_rel_dir(k)).parts
        if len(parent.parts) > len(rel_parts) and parent.parts[-len(rel_parts):] == rel_parts:
            root = Path(*parent.parts[:-len(rel_parts)])
            is_global = root == home or _resolve_safe(root) == home_real
            return is_global, (home if is_global else root)
    return None


def in_skill_root(p: Path) -> bool:
    """判断 p 是不是"标准技能根目录"下的一个条目(不管是全局 ~/ 下还是某个项目下)。用来决定"收编"还是"导入"。"""
    return _skill_entry_host(p) is not None


def adopt_move(src: Path, name: str, lang: str = "zh") -> str:
    """收编的核心动作:移入库、原位置留软链接(失败则提示)。src 若在某个项目的标准位置下,
    顺手把那个项目登记进项目列表并写入 info/exclude,和「扫描项目目录」共用同一份登记表。
    返回附加说明("" = 一切正常,否则是没能留下链接的提示)。"""
    host = _skill_entry_host(src)
    shutil.move(str(src), str(LIB / name))
    note = ""
    try:
        os.symlink(LIB / name, src, target_is_directory=True)
    except OSError:
        if os.name == "nt" and sh(["cmd", "/c", "mklink", "/J", str(src), str(LIB / name)]).returncode == 0:
            pass
        else:
            note = L({"_lang": lang}, "(原位置未能留下链接,请在页面上重新开启)", " (couldn't leave a symlink at the original location — re-enable it on the page)")
    set_origin(name, {"type": "own", "adopted_from": str(src)})
    if host and not host[0]:
        register_target(str(host[1]))
        sync_project_git_exclude(host[1])
    return note


_MANAGED_MARKER_RE = re.compile(r"<!--\s*[a-z0-9_.-]+-managed\b", re.I)


def _locked_by_skill_lock(e: Path) -> bool:
    """目录名是否登记在上层 .skill-lock.json(如外部技能包管理器的锁文件)的 skills 表中。"""
    seen = set()
    for cand_dir in (e.parent.parent, _resolve_safe(e.parent).parent):
        lock = cand_dir / ".skill-lock.json"
        if lock in seen or not lock.is_file():
            continue
        seen.add(lock)
        data = load_json(lock, None)
        if isinstance(data, dict) and isinstance(data.get("skills"), dict) and e.name in data["skills"]:
            return True
    return False


def _has_managed_marker(f: Path) -> bool:
    """SKILL.md 头部是否带有 <!-- <tool>-managed ... --> 的外部工具托管标记。"""
    try:
        with f.open("r", encoding="utf-8", errors="ignore") as fp:
            head = fp.read(2048)
    except OSError:
        return False
    return bool(_MANAGED_MARKER_RE.search(head))


def _tracked_by_project_git(e: Path) -> bool:
    """项目级标准技能目录下的 SKILL.md 是否已被该项目自身的 Git 仓库纳入版本控制。
    只作用于项目级放置点(全局目录即使家目录有 .git 也不拦),且排除本库 HUB 自身。"""
    host = _skill_entry_host(e)
    if host is None or host[0]:
        return False
    repo = _git_repo_of(e)
    if not repo or repo[0] == _resolve_safe(HUB):
        return False
    try:
        rel_f = (e / "SKILL.md").resolve().relative_to(repo[0])
    except (OSError, ValueError):
        return False
    return git(["ls-files", "--error-unmatch", "--", rel_f.as_posix()], cwd=repo[0]).returncode == 0


def _externally_owned(e: Path) -> bool:
    """目录是否明确由外部工具或项目自身 Git 维护(不归本库收编,也不视为本库放出的副本)。"""
    f = e / "SKILL.md"
    return (read_link(f) is not None or _locked_by_skill_lock(e)
            or _has_managed_marker(f) or _tracked_by_project_git(e))


def op_adopt(b):
    src = Path(b["path"]).expanduser()
    src = Path(str(src).rstrip("/"))
    if not (src / "SKILL.md").exists():
        return {"ok": False, "out": L(b, f"{src} 里没有 SKILL.md,不是技能目录", f"No SKILL.md in {src} — not a skill directory")}
    if _tracked_by_project_git(src):
        return {"ok": False, "out": L(b,
            "该技能已纳入项目自身的 Git 版本控制,不能移出收编;如需复制一份进库请用「导入目录」",
            'This skill is tracked by the project\'s own Git repository and cannot be moved out; use "Import Dir" to copy a snapshot instead')}
    if read_link(src) is not None or _externally_owned(src):
        return {"ok": False, "out": L(b,
            "该技能由外部工具维护,直接挪走会破坏其更新;如需复制一份进库请用「导入目录」",
            'This skill is managed by another tool — moving it would break its updates; use "Import Dir" to copy it instead')}
    name = src.name
    if not NAME_RE.match(name):
        return {"ok": False, "out": L(b, "名字须小写字母/数字/连字符,改名后再收编", "Name must be lowercase letters/digits/hyphens — rename it, then adopt again")}
    if (LIB / name).exists():
        return {"ok": False, "out": L(b, f"库里已有同名技能「{name}」,先对比处理", f'A skill named "{name}" already exists in the library — resolve the conflict first')}
    note = adopt_move(src, name, b.get("_lang", "zh"))
    git_commit(f"收编 {name}")
    return {"ok": True, "out": L(b, f"已收编「{name}」入库,原位置用法不变{note}", f'Adopted "{name}" into the library, usage unchanged at the original location{note}')}


def adoptable(e: Path) -> bool:
    """目录算不算"可收编的散装技能":要有真实的 SKILL.md,且不归外部工具或项目自身 Git 管理。"""
    if read_link(e) is not None:
        return False
    f = e / "SKILL.md"
    return f.exists() and not _externally_owned(e)


def op_scan_local(b):
    """扫描全局与/或各项目的各个 .<kind>/skills,找出还没进库的技能。纯本地文件遍历。
    scope: "all"(默认)| "global"(只看 ~/.claude 等全局目录)| "project"(只看已登记项目)。"""
    scope = b.get("scope") or "all"
    found, seen = [], set()

    def check(droot: Path, target: str):
        # target 是机器码("claude" 或 "path::kind"),不在后端拼中文标签——
        # 前端按当前语言展示,跟 warningsHtml() 里的 placeLabel() 用同一套。
        if not droot.is_dir():
            return
        for e in sorted(droot.iterdir()):
            if e.name.startswith(".") or read_link(e) is not None or not e.is_dir():
                continue
            if not adoptable(e):
                continue
            if entry_state(e, e.name) not in ("local-dir", "copy-diverged"):
                continue  # 已是本库的链接/同步副本
            key = str(e.resolve())
            if key in seen:
                continue
            seen.add(key)
            found.append({"path": str(e), "name": e.name, "target": target,
                          "conflict": (LIB / e.name).exists(),
                          "valid": bool(NAME_RE.match(e.name))})

    if scope in ("all", "global"):
        for k in KINDS:
            check(ROOTS[k], k)
    if scope in ("all", "project"):
        for p in read_targets():
            for k in KINDS:
                check(Path(p) / proj_rel_dir(k), f"{p}::{k}")
    return {"ok": True, "found": found}


def op_adopt_bulk(b):
    done, failed = [], []
    for pstr in b.get("paths") or []:
        src = Path(pstr).expanduser()
        r = op_adopt({"path": pstr, "_lang": b.get("_lang", "zh")})
        (done if r["ok"] else failed).append(src.name)
    out = L(b, f"已收编 {len(done)} 个技能", f"Adopted {len(done)} skill(s)") if done else L(b, "没有收编任何技能", "No skills were adopted")
    if failed:
        out += L(b, ";失败: ", "; failed: ") + ", ".join(failed)
    return {"ok": bool(done) or not failed, "out": out}


def op_import(b):
    """从任意目录导入:单个技能目录(内有 SKILL.md),或含多个技能子目录的父目录。
    只认 SKILL.md 这一个标准,目录里其余文件原样保留。
    源如果本来就在标准技能根目录下(某个 .<kind> 的 skills 子目录)且属于可收编的本地散装技能,
    按「收编」处理——移入库、原位置留软链接,跟扫描发现的技能待遇一致;
    否则(普通目录、受项目自身 Git 跟踪或外部工具托管的技能)按「导入」处理——
    复制进库,原目录不动,不会破坏外部工具或项目仓库。"""
    if b.get("probe"):
        src = Path((b.get("path") or "").strip()).expanduser()
        if not src.is_dir():
            return {"ok": False, "out": L(b, "目录不存在", "Directory doesn't exist")}
        items = [src] if (src / "SKILL.md").exists() else \
                [d for d in sorted(src.iterdir()) if d.is_dir() and (d / "SKILL.md").exists()]
        found = []
        for d in items:
            try:
                desc = parse_desc((d / "SKILL.md").read_text())[:80]
            except OSError:
                desc = ""
            will_adopt = in_skill_root(d) and adoptable(d)
            found.append({"path": str(d), "name": d.name, "desc": desc,
                          "conflict": (LIB / d.name).exists(),
                          "valid": bool(NAME_RE.match(d.name)),
                          "willAdopt": will_adopt})
        return {"ok": True, "found": found}
    adopted, copied, notes, failed = [], [], [], []
    for pstr in b.get("paths") or []:
        d = Path(pstr).expanduser()
        name = d.name
        if not d.is_dir() or not (d / "SKILL.md").exists():
            failed.append(f"{name}(" + L(b, "不是技能目录", "not a skill directory") + ")")
            continue
        if not NAME_RE.match(name):
            failed.append(f"{name}(" + L(b, "名字须小写字母/数字/连字符,改名后再导", "name must be lowercase/digits/hyphens, rename then re-import") + ")")
            continue
        if (LIB / name).exists():
            failed.append(f"{name}(" + L(b, "库里已有同名", "already exists in the library") + ")")
            continue
        will_adopt = in_skill_root(d) and adoptable(d)
        if will_adopt:
            note = adopt_move(d, name, b.get("_lang", "zh"))
            adopted.append(name)
            if note:
                notes.append(f"{name}{note}")
        else:
            shutil.copytree(d, LIB / name, ignore=shutil.ignore_patterns(".git", ".DS_Store"))
            set_origin(name, {"type": "own", "imported_from": str(d),
                              "created": datetime.now().isoformat(timespec="seconds")})
            copied.append(name)
    done = adopted + copied
    if done:
        git_commit(f"导入 {', '.join(done)}")
    parts = []
    if adopted:
        parts.append(L(b, f"已收编 {len(adopted)} 个({'、'.join(adopted)}),原位置留了链接",
                       f"Adopted {len(adopted)} ({', '.join(adopted)}), symlink left at the original location"))
    if copied:
        parts.append(L(b, f"已复制导入 {len(copied)} 个({'、'.join(copied)}),原目录不动",
                       f"Copied {len(copied)} ({', '.join(copied)}), original directory untouched"))
    out = ";".join(parts) if parts else L(b, "没有导入任何技能", "No skills were imported")
    if notes:
        out += f";{'; '.join(notes)}"
    if failed:
        out += L(b, ";跳过: ", "; skipped: ") + "; ".join(failed)
    return {"ok": bool(done) or not failed, "out": out}


def op_open(b):
    """在文件管理器里打开技能库目录(或某个技能的目录)。只允许开库内路径。"""
    name = (b.get("name") or "").strip()
    p = LIB / name if name else LIB
    if name and (not NAME_RE.match(name) or not p.is_dir()):
        return {"ok": False, "out": L(b, "技能不存在", "Skill not found")}
    open_in_file_manager(p)
    return {"ok": True, "out": L(b, "已在文件管理器打开", "Opened in file manager")}


def op_pick_dir(b):
    """弹出系统原生的目录选择框,把选中的路径回填到导入框。仅本地可信环境使用,
    服务只监听 127.0.0.1,不会被远程触发。"""
    start = (b.get("start") or "").strip()
    start = str(Path(start).expanduser()) if start and Path(start).expanduser().is_dir() else str(Path.home())
    prompt = L(b, "选择要导入的目录", "Choose a directory to import")
    try:
        if sys.platform == "darwin":
            r = sh(["osascript", "-e",
                    f'POSIX path of (choose folder with prompt "{prompt}" '
                    f'default location (POSIX file "{start}"))'])
            if r.returncode != 0:
                return {"ok": False, "out": ""}  # 用户取消,不算错误
            return {"ok": True, "path": r.stdout.strip()}
        if os.name == "nt":
            ps = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$f=New-Object System.Windows.Forms.FolderBrowserDialog;"
                  f"$f.SelectedPath='{start}';"
                  "if($f.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK){Write-Output $f.SelectedPath}")
            r = sh(["powershell", "-NoProfile", "-Command", ps])
            path = r.stdout.strip()
            return {"ok": bool(path), "path": path}
        for cmd in (["zenity", "--file-selection", "--directory", f"--filename={start}/"],
                    ["kdialog", "--getexistingdirectory", start]):
            if shutil.which(cmd[0]):
                r = sh(cmd)
                return {"ok": r.returncode == 0 and bool(r.stdout.strip()), "path": r.stdout.strip()}
        return {"ok": False, "out": L(b, "没找到系统目录选择器(zenity/kdialog),请在输入框里手动填路径",
                                       "No system directory picker found (zenity/kdialog) — type the path in manually")}
    except Exception as e:
        return {"ok": False, "out": L(b, f"打开目录选择框失败:{e}", f"Failed to open the directory picker: {e}")}


def op_relink(b):
    """把某个放置点上"内容已和库里不同"的独立副本收回为软链接。

    独立副本 = 真目录(非软链接),且内容与 library 不一致。此操作把旧副本
    备份进 attic/trash,再重建一条指向 library 的软链接,使该处重新跟随库。
    库内容视为真源,副本里的本地改动只进备份、不回写库。
    """
    name = (b.get("name") or "").strip()
    target = (b.get("target") or "").strip()
    if not NAME_RE.match(name) or not (LIB / name).is_dir():
        return {"ok": False, "out": L(b, "技能不存在", "Skill not found")}
    dest = resolve_place(target)
    e = dest / name
    st = entry_state(e, name)
    if st != "copy-diverged":
        return {"ok": False, "out": L(b, f"「{name}」在该处不是独立副本(状态:{st}),无需收回", f'"{name}" isn\'t a standalone copy there (state: {st}) — nothing to relink')}
    trash = HUB / "attic" / "trash" / datetime.now().strftime("%Y%m%d-%H%M%S")
    trash.mkdir(parents=True, exist_ok=True)
    shutil.move(str(e), str(trash / name))
    make_link(e, LIB / name)
    if target not in KINDS:
        sync_project_git_exclude(target.partition("::")[0])
    git_commit(f"收回 {name} 副本为软链接({target})")
    return {"ok": True,
            "out": L(b, f"已把「{name}」收回为软链接(跟随库);旧副本备份在 attic/trash",
                    f'Relinked "{name}" to a symlink (follows the library); the old copy is backed up in attic/trash')}


def op_diff(b):
    """只读:返回某放置点副本与库内容的统一 diff。不联网、不写盘。"""
    name = (b.get("name") or "").strip()
    target = (b.get("target") or "").strip()
    if not NAME_RE.match(name) or not (LIB / name).is_dir():
        return {"ok": False, "out": L(b, "技能不存在", "Skill not found")}
    dest = resolve_place(target)
    e = dest / name
    if not e.is_dir():
        return {"ok": False, "out": L(b, "该处没有这个技能的副本", "No copy of this skill at that location")}
    import difflib
    parts = []          # 拼成一段 unified diff 文本
    lib = LIB / name

    def walk(a: Path, b: Path, rel=""):
        a_files = {p.name for p in a.iterdir() if not p.name.startswith(".")} if a.is_dir() else set()
        b_files = {p.name for p in b.iterdir() if not p.name.startswith(".")} if b.is_dir() else set()
        for fn in sorted(a_files | b_files):
            ap, bp, r = a / fn, b / fn, (rel + "/" + fn).lstrip("/")
            if ap.is_dir() and bp.is_dir():
                walk(ap, bp, r)
            elif ap.is_dir() or bp.is_dir():
                parts.append(f"文件/目录类型不同:{r}")
            else:
                at = ap.read_text(errors="replace").splitlines(keepends=True) if ap.is_file() else []
                bt = bp.read_text(errors="replace").splitlines(keepends=True) if bp.is_file() else []
                if at != bt:
                    parts.extend(difflib.unified_diff(
                        at, bt, fromfile=f"library/{name}/{r}", tofile=f"{target}/{name}/{r}"))
    walk(lib, e)
    return {"ok": True, "diff": "".join(parts)}   # 空串:前端用已本地化的 m_diff_none 兜底,见 showDiff()


def op_set_delete(b):
    name = (b.get("name") or "").strip()
    f = SETS / f"{name}.txt"
    if not NAME_RE.match(name) or not f.exists():
        return {"ok": False, "out": L(b, "组合不存在", "Set not found")}
    f.unlink()
    git_commit(f"删除组合 {name}")
    return {"ok": True, "out": L(b, f"已删除组合「{name}」(组合只是清单,技能本身不受影响)", f'Deleted set "{name}" (a set is just a list — the skills themselves are unaffected)')}


def op_source_add(b):
    """用户点了「下载来源」才会执行的联网动作。只克隆,不引入、不启用、不执行任何内容。"""
    url = b["url"].strip()
    name = (b.get("name") or "").strip() or re.sub(r"\.git$", "", url.rstrip("/").split("/")[-1])
    if not NAME_RE.match(name):
        return {"ok": False, "out": L(b, "来源名只能用小写字母、数字、连字符(可在输入框指定)", "Source name must be lowercase letters/digits/hyphens (you can set it in the input box)")}
    if (VENDOR / name).exists():
        return {"ok": False, "out": L(b, f"来源「{name}」已存在", f'Source "{name}" already exists')}
    VENDOR.mkdir(exist_ok=True)
    r = git(["clone", url, str(VENDOR / name)], timeout=600)
    if r.returncode != 0:
        return {"ok": False, "out": L(b, f"克隆失败: {r.stderr[:300]}", f"Clone failed: {r.stderr[:300]}")}
    return {"ok": True, "out": L(b, f"已下载来源「{name}」。在下方挑选要引入的技能;"
            "引入前请自行阅读内容,本工具不验证第三方内容的安全性",
            f'Downloaded source "{name}". Pick the skills to import below; '
            "please read the content before importing — this tool doesn't vet third-party content")}


def op_source_import(b):
    source, subpath, mode = b["source"], b["subpath"], b["mode"]
    if not NAME_RE.match(source) or not (VENDOR / source).is_dir():
        return {"ok": False, "out": L(b, "来源不存在", "Source not found")}
    src = VENDOR / source / subpath
    try:
        if not src.resolve().is_relative_to((VENDOR / source).resolve()):
            return {"ok": False, "out": L(b, "路径不合法", "Invalid path")}   # subpath 试图跳出来源目录(.. 或符号链接),不处理
    except OSError:
        return {"ok": False, "out": L(b, "路径不合法", "Invalid path")}
    if not (src / "SKILL.md").exists():
        return {"ok": False, "out": L(b, "来源里没有这个技能", "This skill isn't in the source")}
    name = (b.get("newname") or "").strip() or src.name
    if not NAME_RE.match(name):
        return {"ok": False, "out": L(b, "技能名不合法", "Invalid skill name")}
    if (LIB / name).exists():
        return {"ok": False, "out": L(b, f"库里已有「{name}」,换个名字引入", f'"{name}" already exists in the library — import with a different name')}
    commit = git(["rev-parse", "--short", "HEAD"], cwd=VENDOR / source).stdout.strip() or "worktree"
    # 两种模式都物化快照进库(主权隔离:vendor 怎么变都不直接生效);
    # 区别只在于 ref 可在你手动检查、确认后跟进上游更新,copy 从此与上游脱钩。
    sync_snapshot(name, src)
    set_origin(name, {"type": mode if mode in ("copy", "ref") else "copy",
                      "source": source, "subpath": subpath, "commit": commit})
    git_commit(f"引入 {name}(来自 {source},{mode})")
    return {"ok": True, "out": L(b, f"已引入「{name}」(当前版本的快照)。开关默认关闭,开启前请自行阅读内容",
                                 f'Imported "{name}" (a snapshot of the current version). Off by default — please read the content before enabling it')}


def op_source_fork(b):
    """把跟随更新的技能转成独立副本(内容已是快照,只改归属)。"""
    name = b["name"]
    info = origins().get(name)
    if not info or info.get("type") != "ref":
        return {"ok": False, "out": L(b, "只有跟随更新的技能才需要转独立副本", "Only skills following updates need to be converted to a standalone copy")}
    p = LIB / name
    if read_link(p) is not None:  # 旧版遗留:先物化
        real = Path(os.readlink(p))
        remove_entry(p)
        shutil.copytree(real, p, ignore=shutil.ignore_patterns(".git", ".DS_Store"))
    info["type"] = "copy"
    set_origin(name, info)
    git_commit(f"{name} 转为独立副本")
    return {"ok": True, "out": L(b, f"「{name}」已转为独立副本,以后可自由编辑,不再跟随来源更新",
                                 f'"{name}" is now a standalone copy — freely editable, no longer follows source updates')}


def op_source_remove(b):
    source = b["source"]
    used = [sk for sk, i in origins().items() if i.get("source") == source and i.get("type") == "ref"]
    if used:
        return {"ok": False, "out": L(b, f"还有跟随更新的技能在用这个来源: {', '.join(used)}。先删除它们或转成独立副本。",
                                       f"Skills still follow updates from this source: {', '.join(used)}. Delete them or convert to standalone copies first.")}
    shutil.rmtree(VENDOR / source, ignore_errors=True)
    return {"ok": True, "out": L(b, f"已移除来源「{source}」", f'Removed source "{source}"')}


def op_settings(b):
    if "clean_empty_dirs" in b:
        c = ui_conf()
        c["clean_empty_dirs"] = bool(b["clean_empty_dirs"])
        save_json(UI_CONF_FILE, c)
    return {"ok": True, "out": L(b, "已保存", "Saved")}


def op_targets_clean(b):
    removed = clean_targets()
    return {"ok": True, "out": L(b, f"已清理 {len(removed)} 个失效项目" if removed else "没有需要清理的项目",
                                 f"Cleaned up {len(removed)} stale project(s)" if removed else "No stale projects to clean up")}


def op_save_set(b):
    name = (b.get("name") or "").strip()
    if not NAME_RE.match(name):
        return {"ok": False, "out": L(b, "组合名只能用小写字母、数字、连字符", "Set name must be lowercase letters, digits, or hyphens")}
    SETS.mkdir(exist_ok=True)
    (SETS / f"{name}.txt").write_text(b["content"])
    git_commit(f"编辑组合 {name}")
    return {"ok": True, "out": L(b, "组合已保存", "Set saved")}


POST_OPS = {
    "/api/toggle": op_toggle, "/api/set-apply": op_set_apply, "/api/skill": op_save_skill,
    "/api/new": op_new, "/api/delete": op_delete, "/api/adopt": op_adopt,
    "/api/source/add": op_source_add, "/api/source/import": op_source_import,
    "/api/source/fork": op_source_fork, "/api/source/remove": op_source_remove,
    "/api/settings": op_settings, "/api/targets/clean": op_targets_clean,
    "/api/set": op_save_set, "/api/set-delete": op_set_delete,
    "/api/scan": op_scan_local, "/api/adopt-bulk": op_adopt_bulk,
    "/api/import": op_import, "/api/open": op_open, "/api/pick-dir": op_pick_dir,
    "/api/relink": op_relink, "/api/diff": op_diff,
    "/api/source/check": lambda b: {"ok": True, **source_check(b["source"], b.get("_lang", "zh"))},
    "/api/source/update": lambda b: source_update(b["source"], b.get("token"), b.get("_lang", "zh")),
    "/api/update-check": op_update_check, "/api/update-apply": op_update_apply,
    "/api/sync-bind": op_sync_bind, "/api/sync-now": op_sync_now,
    "/api/profile-restore": op_profile_restore,
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _write_allowed(self) -> bool:
        """写 API 的授权校验,不依赖页面流程:
        loopback Host + 同源 Origin + JSON Content-Type + 页面会话令牌,缺一不可。"""
        allowed = {f"127.0.0.1:{SERVER_PORT}", f"localhost:{SERVER_PORT}"}
        if (self.headers.get("Host") or "").strip() not in allowed:
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if origin and origin not in {f"http://{h}" for h in allowed}:
            return False
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return False
        return secrets.compare_digest(self.headers.get("X-Hub-Token") or "", CSRF_TOKEN)

    def do_GET(self):
        path = self.path.partition("?")[0]
        query = self.path.partition("?")[2]
        q = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
        b = {"_lang": "en" if q.get("lang") == "en" else "zh"}
        if path == "/":
            page = build_page() if os.environ.get("SKILLS_HUB_DEV") else PAGE
            body = page.replace("__CSRF__", CSRF_TOKEN).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/state":
            try:
                self._json(api_state())
            except Exception as e:
                self._json({"ok": False, "out": L(b, f"读取状态失败: {e}", f"Failed to read state: {e}")}, 500)
        elif path == "/api/skill":
            name = unquote(q.get("name", ""))
            f = LIB / name / "SKILL.md"
            if not NAME_RE.match(name) or not f.exists():
                return self._json({"ok": False, "out": L(b, "技能不存在", "Skill not found")}, 404)
            self._json({"ok": True, "content": f.read_text(),
                        "readonly": (origins().get(name) or {}).get("type") == "ref"})
        elif path == "/api/usage":
            try:
                self._json({"ok": True, "skills": usage_log.stats()})
            except Exception as e:
                self._json({"ok": False, "out": L(b, f"统计失败: {e}", f"Failed to compute usage stats: {e}")}, 500)
        elif path == "/api/lint":
            try:
                self._json(api_lint())
            except Exception as e:
                self._json({"ok": False, "out": L(b, f"完整性检查失败: {e}", f"Integrity check failed: {e}")}, 500)
        else:
            self._json({"ok": False, "out": "not found"}, 404)

    def do_POST(self):
        path = self.path.partition("?")[0]
        op = POST_OPS.get(path)
        lang = "en" if self.headers.get("X-Hub-Lang") == "en" else "zh"
        if not op:
            return self._json({"ok": False, "out": "not found"}, 404)
        if not self._write_allowed():
            return self._json({"ok": False, "out": L({"_lang": lang}, "请求被拒绝(仅限本页面发起的操作)", "Request rejected (only actions from this page are allowed)")}, 403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            body["_lang"] = lang
            res = op(body)
            self._json(res if isinstance(res, dict) else {"ok": True})
        except Exception as e:
            self._json({"ok": False, "out": L({"_lang": lang}, f"操作失败: {e}", f"Operation failed: {e}")}, 500)


WEB_DIR = Path(__file__).resolve().parent / "web"   # 跟代码走,不跟数据根(SKILLS_HUB_ROOT)走


def build_page() -> str:
    """把 web/ 下的四个文件拼成单页:仍是一次请求、无静态路由,页面与后端同源同令牌。
    设 SKILLS_HUB_DEV=1 时每次请求都重新拼,改前端不用重启服务。"""
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    return (html.replace("/*__CSS__*/", (WEB_DIR / "app.css").read_text(encoding="utf-8"))
                .replace("/*__I18N__*/", (WEB_DIR / "i18n.js").read_text(encoding="utf-8"))
                .replace("/*__JS__*/", (WEB_DIR / "app.js").read_text(encoding="utf-8")))


PAGE = build_page()


def ensure_hub():
    """首次运行时把库目录和本地 git 仓库(变更历史 = 回滚路径)准备好。纯本地,不联网。"""
    LIB.mkdir(parents=True, exist_ok=True)
    SETS.mkdir(parents=True, exist_ok=True)
    NO_HOOKS_DIR.mkdir(parents=True, exist_ok=True)
    if not (HUB / ".git").exists():
        git(["init"], cwd=HUB)
        git_commit("初始化技能库")


# ---------- Git 缺失时的引导页(自包含,不依赖正常启动流程) ----------

def git_available():
    """检查系统是否安装了 git。"""
    try:
        subprocess.run(["git", "--version"], capture_output=True, timeout=5)
        return True
    except (FileNotFoundError, OSError):
        return False


GIT_MISSING_PAGE = r"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Skills Hub - 需要 Git</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Crect width='100' height='100' rx='24' fill='%23c22f2f'/%3E%3Ctext x='50' y='72' font-size='60' text-anchor='middle' fill='%23fff'%3E✦%3C/text%3E%3C/svg%3E">
<style>
:root{--bg:#f4f5f7;--card:#fff;--ink:#181f2a;--muted:#68717f;--line:#e4e7ec;
--accent:#4655d4;--accent-soft:#eef0fd;--bad:#c22f2f;--badbg:#fde7e7;--ok:#188945;--okbg:#e3f5ea;--r:14px;--rs:9px}
@media(prefers-color-scheme:dark){:root{--bg:#101318;--card:#1b202a;--ink:#e8ebf1;--muted:#9aa4b2;--line:#2a303c;--accent:#7d8cf8;--accent-soft:#232a4d;--bad:#f27b7b;--badbg:#3d1a1a;--ok:#5fd08c;--okbg:#15301f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.65 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
display:flex;align-items:center;justify-content:center;min-height:100vh;padding:20px}
.box{max-width:620px;width:100%}
.logo{display:flex;align-items:center;gap:12px;margin-bottom:20px}
.logo .ic{width:40px;height:40px;border-radius:12px;background:var(--bad);color:#fff;display:flex;align-items:center;justify-content:center;font-size:20px;flex:none}
.logo b{font-size:20px}.logo .sub{font-size:12px;color:var(--muted)}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:24px 24px;margin-bottom:16px}
.alert{background:var(--badbg);color:var(--bad);border-radius:var(--rs);padding:8px 16px;font-size:14px;margin-bottom:16px}
h2{font-size:14px;margin:0 0 8px}
.hint{color:var(--muted);font-size:12px;line-height:1.8}
code{background:rgba(0,0,0,.08);border-radius:4px;padding:1px 4px;font:13px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media(prefers-color-scheme:dark){code{background:rgba(255,255,255,.1)}}
.prompt-box{background:var(--bg);border:1px solid var(--line);border-radius:var(--rs);padding:12px 16px;margin-top:8px;position:relative}
.prompt-box pre{margin:0;white-space:pre-wrap;word-break:break-word;font:13px/1.6 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.btn-row{display:flex;gap:8px;margin-top:16px}
button{font:inherit;font-size:14px;padding:8px 16px;border-radius:var(--rs);border:1px solid var(--line);
background:var(--card);color:var(--ink);cursor:pointer;transition:border-color .12s}
button:hover{border-color:var(--accent)}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:500}
button.ghost{background:none}
.ok-msg{background:var(--okbg);color:var(--ok);border-radius:var(--rs);padding:12px 16px;margin-top:12px;display:none}
.ok-msg.show{display:block}
.toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:var(--ink);color:var(--bg);
padding:8px 20px;border-radius:12px;font-size:14px;opacity:0;transition:.25s;pointer-events:none}
.toast.show{opacity:.95}
.tabs{display:flex;gap:0;margin-top:12px;border-bottom:1px solid var(--line)}
.tab{padding:8px 16px;cursor:pointer;border-bottom:2px solid transparent;color:var(--muted);font-size:12px}
.tab.active{color:var(--accent);border-bottom-color:var(--accent);font-weight:500}
.tab-content{display:none;padding-top:12px}.tab-content.active{display:block}
</style></head><body>
<div class="box">
  <div class="logo"><div class="ic">✦</div><div><b>Skills Hub</b><div class="sub">一处管理 · 处处可用</div></div></div>
  <div class="card">
    <div class="alert">⚠ Skills Hub 需要 Git 才能运行。检测到系统未安装 Git。</div>
    <p class="hint">Skills Hub 用 Git 记录技能的每次变更(新增、编辑、删除),这是你的回滚路径。没有 Git,管理台无法启动。</p>

    <h2 style="margin-top:16px">安装 Git</h2>
    <div class="tabs">
      <div class="tab active" onclick="switchTab('mac')">macOS</div>
      <div class="tab" onclick="switchTab('win')">Windows</div>
    </div>
    <div id="tab-mac" class="tab-content active">
      <div class="hint">任选一种方式:</div>
      <div class="prompt-box"><pre>brew install git</pre></div>
      <div class="hint" style="margin:8px 0">或者(安装 Xcode Command Line Tools,含 Git):</div>
      <div class="prompt-box"><pre>xcode-select --install</pre></div>
    </div>
    <div id="tab-win" class="tab-content">
      <div class="hint">任选一种方式:</div>
      <div class="prompt-box"><pre>winget install Git.Git</pre></div>
      <div class="hint" style="margin:8px 0">或者从官网下载安装包:</div>
      <div class="prompt-box"><pre>https://git-scm.com/download/win</pre></div>
    </div>

    <h2 style="margin-top:20px">让 AI 帮你安装</h2>
    <div class="hint">把下面的 prompt 复制给你的 AI agent,它会检测平台并自动安装:</div>
    <div class="prompt-box">
      <pre>帮我安装 Git。先检测操作系统(macOS 或 Windows),然后用合适的方式安装(brew install git / xcode-select --install / winget install Git.Git)。安装完成后运行 git --version 确认安装成功。</pre>
      <button class="ghost" style="position:absolute;top:8px;right:8px;font-size:12px;padding:4px 8px" onclick="copyPrompt()">复制</button>
    </div>

    <div class="ok-msg" id="okMsg">✓ Git 已安装!请点击下方「重启管理台」,或重新双击启动脚本。</div>
    <div class="btn-row">
      <button class="primary" onclick="recheck()">已安装,重新检查</button>
      <button class="ghost" onclick="recheck()">重启管理台</button>
      <button class="ghost" onclick="exitApp()" style="margin-left:auto">退出</button>
    </div>
  </div>
</div>
<div class="toast" id="toast"></div>
<script>
function switchTab(t){document.querySelectorAll('.tab').forEach((e,i)=>e.classList.toggle('active',i===(t==='mac'?0:1)));
  document.getElementById('tab-mac').classList.toggle('active',t==='mac');
  document.getElementById('tab-win').classList.toggle('active',t==='win')}
function copyPrompt(){const t=document.querySelector('.prompt-box pre').textContent;
  navigator.clipboard.writeText(t).then(()=>showToast('已复制到剪贴板')).catch(()=>showToast('复制失败,请手动选中复制'))}
function showToast(m){const t=document.getElementById('toast');t.textContent=m;t.classList.add('show');
  setTimeout(()=>t.classList.remove('show'),2500)}
async function recheck(){
  const r=await fetch('/api/recheck').then(r=>r.json()).catch(()=>({git:false}));
  if(r.git){document.getElementById('okMsg').classList.add('show');
    showToast('Git 已检测到!正在重启…');setTimeout(()=>location.reload(),2000)}
  else{showToast('仍未检测到 Git,请先安装')}}
async function exitApp(){await fetch('/api/exit').catch(()=>{});showToast('正在退出…');setTimeout(()=>window.close(),1000)}
</script>
</body></html>
"""


class GitMissingHandler(BaseHTTPRequestHandler):
    """Git 缺失时的最小 Handler:只服务引导页和 recheck/exit 两个只读 API。"""
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/" or self.path == "":
            body = GIT_MISSING_PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/recheck":
            self._json({"git": git_available()})
        elif self.path == "/api/exit":
            self._json({"ok": True})
            threading.Timer(0.3, os._exit, args=[0]).start()
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


# ---------- Windows 常驻(登录自启 + 无窗口后台,仅 Windows 生效) ----------
# 方案:schtasks /Create /SC ONLOGON 注册当前用户的登录任务,用 pythonw.exe 无窗口运行,
# 关掉终端服务不掉、登录自动拉起;不需要管理员权限,schtasks /Delete 可干净撤销。
# 注册与否完全由用户显式选择:要么首次交互启动时回答 Y,要么手动跑 --install-autostart,
# 绝不默默注册。选择记录在 .state/windows-autostart.json,删掉该文件可重新触发询问。

WIN_TASK_NAME = "SkillsHubWebUI"
WIN_AUTOSTART_MARKER = HUB / ".state" / "windows-autostart.json"


def is_windows():
    return os.name == "nt"


def windows_pythonw(executable):
    """给定 python.exe 路径,返回同目录的 pythonw.exe(存在才换,否则原样返回)。
    pythonw 无控制台窗口,适合常驻;py 启动器下 sys.executable 也指向真实 python.exe。"""
    p = Path(executable)
    if p.name.lower() == "python.exe":
        w = p.with_name("pythonw.exe")
        if w.exists():
            return str(w)
    return str(executable)


def windows_task_command(python_exe, script, port=PORT):
    """schtasks /TR 要执行的命令串:路径带引号防空格,--no-open 后台启动不弹浏览器。"""
    cmd = f'"{python_exe}" "{script}" --no-open'
    if port != PORT:
        cmd += f" --port {port}"
    return cmd


def windows_schtasks_create_args(command, task_name=WIN_TASK_NAME):
    return ["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/TN", task_name, "/TR", command]


def windows_schtasks_delete_args(task_name=WIN_TASK_NAME):
    return ["schtasks", "/Delete", "/F", "/TN", task_name]


def windows_schtasks_run_args(task_name=WIN_TASK_NAME):
    return ["schtasks", "/Run", "/TN", task_name]


def load_autostart_marker():
    return load_json(WIN_AUTOSTART_MARKER, {})


def save_autostart_marker(choice, command=""):
    WIN_AUTOSTART_MARKER.parent.mkdir(parents=True, exist_ok=True)
    WIN_AUTOSTART_MARKER.write_text(json.dumps({
        "choice": choice, "task": WIN_TASK_NAME, "command": command,
        "at": datetime.now().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=1), encoding="utf-8")


def should_prompt_autostart(windows, stdin_isatty, marker):
    """是否在启动时询问"要不要常驻":仅 Windows、有交互终端、且用户从未做过选择时问一次。
    纯决策函数,方便单测;pythonw/计划任务里 stdin 不是 tty,永远不会误弹询问。"""
    return bool(windows and stdin_isatty and not marker.get("choice"))


def install_windows_autostart(port=PORT):
    """注册登录自启任务(仅 Windows)。返回进程退出码。"""
    if not is_windows():
        print("--install-autostart 仅在 Windows 上有效;macOS 由 launchd 管理(见 README)。")
        return 1
    command = windows_task_command(
        windows_pythonw(sys.executable), str(Path(__file__).resolve()), port)
    r = sh(windows_schtasks_create_args(command))
    if r.returncode != 0:
        print("注册登录自启失败(schtasks /Create):")
        print(((r.stderr or "") + (r.stdout or "")).strip())
        return 1
    save_autostart_marker("yes", command)
    print(f"已注册登录自启任务 {WIN_TASK_NAME}:登录后自动在后台运行,关终端不影响服务。")
    print("撤销方式: py webui.py --uninstall-autostart")
    return 0


def uninstall_windows_autostart():
    """撤销登录自启任务并记住"不要常驻"(仅 Windows)。返回进程退出码。"""
    if not is_windows():
        print("--uninstall-autostart 仅在 Windows 上有效。")
        return 1
    r = sh(windows_schtasks_delete_args())
    if r.returncode != 0:
        print(f"任务 {WIN_TASK_NAME} 不存在或删除失败:")
        print(((r.stderr or "") + (r.stdout or "")).strip())
    else:
        print(f"已撤销登录自启任务 {WIN_TASK_NAME}。")
    save_autostart_marker("no")
    print("已记住选择;之后启动都是前台运行,重新常驻用 --install-autostart。")
    return 0


def maybe_ask_windows_autostart(port=PORT):
    """Windows 首次交互启动时问一次是否常驻。返回 True 表示已交给后台任务、本进程不再起服务。"""
    try:
        isatty = bool(sys.stdin and sys.stdin.isatty())
    except (AttributeError, ValueError):
        isatty = False
    if not should_prompt_autostart(is_windows(), isatty, load_autostart_marker()):
        return False
    print("是否设置常驻后台 + 登录自启?(选 Y 后关掉这个窗口服务也不会停,可随时撤销)")
    print("Set up background service + start at logon? (Y = yes / N = run in this window)")
    try:
        ans = input("[Y/N] > ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("未选择,本次前台运行(下次启动会再问)。")
        return False
    if ans not in ("y", "yes"):
        save_autostart_marker("no")
        print("好的,前台运行,关窗口即停;以后想常驻: py webui.py --install-autostart")
        return False
    if install_windows_autostart(port) != 0:
        print("注册失败,本次改为前台运行。")
        return False
    r = sh(windows_schtasks_run_args())
    if r.returncode != 0:
        print("后台任务未能立即启动(登录自启仍已注册),本次改为前台运行。")
        return False
    time.sleep(1.5)
    print(f"后台服务已启动: http://127.0.0.1:{port}(本窗口可以关掉了)")
    webbrowser.open(f"http://127.0.0.1:{port}")
    return True


def serve_git_missing(port=PORT, open_browser=True):
    """Git 未安装时启动的最小服务:只展示安装引导页,不调 ensure_hub、不需要 Git。"""
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), GitMissingHandler)
    except OSError:
        print(f"端口 {port} 已被占用,管理台可能已在运行(无 Git 模式)。")
        return None
    print(f"⚠ Git 未安装,展示安装引导页: http://127.0.0.1:{port}")
    print("安装 Git 后重启管理台。")
    if open_browser:
        threading.Timer(0.6, webbrowser.open, args=[f"http://127.0.0.1:{port}"]).start()
    return srv


def serve(port=PORT, open_browser=True):
    global SERVER_PORT
    os.chdir(HUB)
    ensure_hub()
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        print(f"端口 {port} 已被占用,管理台可能已在运行。")
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{port}")
        return None
    SERVER_PORT = port
    global _SERVING
    _SERVING = True
    print(f"skills-hub 管理台: http://127.0.0.1:{port}")
    if open_browser:
        threading.Timer(0.6, webbrowser.open, args=[f"http://127.0.0.1:{port}"]).start()
    return srv


def main():
    port = PORT
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    # Windows 常驻的显式开关(其他平台只打印提示,不做任何事)
    if "--install-autostart" in sys.argv:
        sys.exit(install_windows_autostart(port))
    if "--uninstall-autostart" in sys.argv:
        sys.exit(uninstall_windows_autostart())
    # Git 是硬依赖:没有 Git 时不进 ensure_hub,启动最小引导页服务
    if not git_available():
        srv = serve_git_missing(port, open_browser="--no-open" not in sys.argv)
        if srv is None:
            return
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return
    # Windows 首次交互启动:显式询问是否常驻;交给后台任务后本进程直接退出
    if maybe_ask_windows_autostart(port):
        return
    srv = serve(port, open_browser="--no-open" not in sys.argv)
    if srv is None:
        return
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
