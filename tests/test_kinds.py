# 目录族(KINDS)的回归测试:新增一族(zcode / workbuddy)后,发现·放置·前端渲染都跟着走。
# 运行:  python3 -m unittest discover -s tests -v
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="hub-kinds-test-"))
os.environ.setdefault("SKILLS_HUB_ROOT", str(TMP / "hub"))

sys.path.insert(0, str(REPO))
import webui  # noqa: E402  (必须在设好 SKILLS_HUB_ROOT 之后导入)

NEW_KINDS = ("opencode", "dsh", "zcode", "workbuddy", "workbuddy_ai", "qoder", "qoder_cn", "antigravity")


class KindsTests(unittest.TestCase):
    """全局放置点一律指进临时目录,测试绝不触碰真实家目录。"""

    @classmethod
    def setUpClass(cls):
        webui.ensure_hub()

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(dir=TMP))
        self._old_roots = dict(webui.ROOTS)
        for k in webui.KINDS:
            webui.ROOTS[k] = self.home / webui.kind_rel_root(k)
        self._made = []

    def tearDown(self):
        webui.ROOTS.update(self._old_roots)
        for name in self._made:
            shutil.rmtree(webui.LIB / name, ignore_errors=True)
            webui.set_origin(name, None)

    def make_skill(self, name):
        d = webui.LIB / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: 测试\n---\n正文\n")
        self._made.append(name)
        return d

    def test_kinds_registered_with_home_roots(self):
        for k in NEW_KINDS:
            self.assertIn(k, webui.KINDS)
            self.assertIn(k, webui.KIND_META)
        self.assertEqual(webui.resolve_place("opencode"), self.home / ".config/opencode/skills")
        self.assertEqual(webui.resolve_place("dsh"), self.home / ".dsh/skills")
        self.assertEqual(webui.resolve_place("zcode"), self.home / ".zcode/skills")
        self.assertEqual(webui.resolve_place("workbuddy_ai"), self.home / ".workbuddy-ai/skills")
        self.assertEqual(webui.resolve_place("antigravity"), self.home / ".gemini/config/skills")
        self.assertEqual(webui.resolve_place("/p::opencode"), Path("/p/.opencode/skills"))
        self.assertEqual(webui.resolve_place("/p::dsh"), Path("/p/.dsh/skills"))
        self.assertEqual(webui.resolve_place("/p::workbuddy"), Path("/p/.workbuddy/skills"))
        self.assertEqual(webui.resolve_place("/p::workbuddy_ai"), Path("/p/.workbuddy-ai/skills"))
        self.assertEqual(webui.resolve_place("/p::antigravity"), Path("/p/.agent/skills"))

    def test_toggle_places_link_in_new_kind(self):
        self.make_skill("kind-skill")
        for k in NEW_KINDS:
            r = webui.op_toggle({"target": k, "skill": "kind-skill", "on": True})
            self.assertTrue(r["ok"], r)
            entry = webui.ROOTS[k] / "kind-skill"
            self.assertIsNotNone(webui.read_link(entry), f"{k} 应放的是链接")
            webui.op_toggle({"target": k, "skill": "kind-skill", "on": False})
            self.assertEqual(webui.entry_state(entry, "kind-skill"), "absent")

    def test_scan_finds_unmanaged_skill_in_new_kind(self):
        for k in NEW_KINDS:
            d = webui.ROOTS[k] / f"loose-{k}"
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(f"---\nname: loose-{k}\ndescription: x\n---\n")
        found = webui.op_scan_local({"scope": "global"})["found"]
        by_target = {f["target"]: f["name"] for f in found}
        for k in NEW_KINDS:
            self.assertEqual(by_target.get(k), f"loose-{k}", f"{k} 下的库外技能应被扫到")

    def test_in_skill_root_covers_new_kinds(self):
        for k in NEW_KINDS:
            self.assertTrue(webui.in_skill_root(Path(f"/x/{webui.proj_rel_dir(k)}/some-skill")), k)
            self.assertTrue(webui.in_skill_root(self.home / webui.kind_rel_root(k) / "some-skill"), k)
        self.assertFalse(webui.in_skill_root(Path("/x/.zcodeish/skills/some-skill")))
        # 非家目录的全局专属路径(.gemini/config/skills)绝不能被误判为项目级技能根
        self.assertIsNone(webui._skill_entry_host(Path("/x/.gemini/config/skills/some-skill")))
        self.assertFalse(webui.in_skill_root(Path("/x/.gemini/config/skills/some-skill")))
        # 全局多层路径(如 ~/.gemini/config/skills/foo)收编时不应把 ~/.gemini 误登记为项目
        d = webui.ROOTS["antigravity"] / "adopt-agy"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("---\nname: adopt-agy\ndescription: x\n---\n")
        self._made.append("adopt-agy")
        r = webui.op_adopt({"path": str(d)})
        self.assertTrue(r["ok"], r)
        self.assertNotIn(str(self.home / ".gemini"), webui.read_targets())

    def test_skill_entry_host_resolves_symlinks_and_rejects_non_home_global_rel(self):
        # 1. 非家目录的 .gemini/config/skills 在导入探测时应走复制(willAdopt=False),避免留下脏软链
        non_home = Path(tempfile.mkdtemp(dir=TMP))
        stray = non_home / ".gemini/config/skills/stray-agy"
        stray.mkdir(parents=True)
        (stray / "SKILL.md").write_text("---\nname: stray-agy\ndescription: stray\n---\n")
        probe = webui.op_import({"path": str(stray), "probe": True})
        self.assertTrue(probe["ok"], probe)
        self.assertFalse(probe["found"][0]["willAdopt"])

        # 2. 项目级 Antigravity 只认 .agent/skills
        self.assertEqual(
            webui._skill_entry_host(Path("/x/.agent/skills/proj-agy")),
            (False, Path("/x")),
        )

        # 3. 通过软链接前缀访问 ROOTS 或 Path.home() 时,仍识别为全局 (True, home)
        sym_home = Path(tempfile.mkdtemp(dir=TMP)) / "home-link"
        os.symlink(self.home, sym_home)
        for k in ("claude", "antigravity", "workbuddy_ai"):
            webui.ROOTS[k].mkdir(parents=True, exist_ok=True)
            host = webui._skill_entry_host(sym_home / webui.kind_rel_root(k) / "sym-skill")
            self.assertIsNotNone(host, k)
            self.assertTrue(host[0], f"{k} 经软链接访问仍应识别为全局")

        real_home = self.home.resolve()
        with mock.patch.object(Path, "home", return_value=real_home):
            # sym_home/.agent/skills/foo 的 root 解析后等于 Path.home().resolve() -> 全局
            host_agent = webui._skill_entry_host(sym_home / ".agent/skills/home-agent-skill")
            self.assertEqual(host_agent, (True, real_home))
            host_gem = webui._skill_entry_host(sym_home / ".gemini/config/skills/home-gem-skill")
            self.assertEqual(host_gem, (True, real_home))

    def test_scan_range_title_uses_proj_rel_not_raw_kind_names(self):
        self.assertNotIn("kindBraceList", webui.PAGE)
        self.assertIn("projScanPattern", webui.PAGE)
        self.assertIn("projRel(x.kind)", webui.PAGE)

    def test_skillctl_normalizes_hyphen_kinds_trailing_slash_and_symlink_targets(self):
        box = Path(tempfile.mkdtemp(dir=TMP))
        hub = (box / "hub").resolve()
        (hub / "library" / "ctl-skill").mkdir(parents=True)
        (hub / "library" / "ctl-skill" / "SKILL.md").write_text(
            "---\nname: ctl-skill\ndescription: cli test\n---\n"
        )
        fake_home = (box / "home").resolve()
        fake_home.mkdir()
        real_proj = (box / "real-repo").resolve()
        real_proj.mkdir()
        subprocess.run(["git", "init"], cwd=real_proj, check=True, capture_output=True)
        sym_proj = box / "sym-repo"
        os.symlink(real_proj, sym_proj)

        env = {**os.environ, "SKILLS_HUB_ROOT": str(hub), "HOME": str(fake_home)}
        ctl = str(REPO / "skillctl")

        # 1) 连字符别名 workbuddy-ai 全局开启:落入 .workbuddy-ai/skills,绝不落入 .workbuddy_ai
        r1 = subprocess.run([ctl, "enable", "workbuddy-ai", "ctl-skill"],
                            env=env, capture_output=True, text=True, check=True)
        self.assertTrue((fake_home / ".workbuddy-ai/skills/ctl-skill").is_symlink(), r1.stdout)
        self.assertFalse((fake_home / ".workbuddy_ai").exists())

        # 2) 项目路径带末尾斜杠 + ::antigravity + 软链接目录:输出无 //,targets.txt 记物理路径,git status 干净
        r2 = subprocess.run([ctl, "enable", f"{sym_proj}/::antigravity", "ctl-skill"],
                            env=env, capture_output=True, text=True, check=True)
        self.assertNotIn("//", r2.stdout)
        self.assertTrue((real_proj / ".agent/skills/ctl-skill").is_symlink())
        targets = (hub / "targets.txt").read_text().splitlines()
        self.assertEqual(targets, [str(real_proj)])
        st = subprocess.run(["git", "status", "--porcelain"], cwd=real_proj,
                            capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(st, "")

        # 3) 项目级连字符别名 ::workbuddy-ai 开启与关闭
        subprocess.run([ctl, "enable", f"{sym_proj}/::workbuddy-ai", "ctl-skill"],
                       env=env, capture_output=True, text=True, check=True)
        self.assertTrue((real_proj / ".workbuddy-ai/skills/ctl-skill").is_symlink())
        subprocess.run([ctl, "disable", f"{sym_proj}/::workbuddy-ai", "ctl-skill"],
                       env=env, capture_output=True, text=True, check=True)
        self.assertFalse((real_proj / ".workbuddy-ai/skills/ctl-skill").exists())

    def test_state_exposes_kind_list_for_frontend(self):
        webui.ROOTS["zcode"].mkdir(parents=True)
        st = webui.api_state()
        kinds = {x["kind"]: x for x in st["kinds"]}
        for k in webui.KINDS:
            self.assertIn(k, kinds)
            self.assertEqual(kinds[k]["root"], f"~/{webui.kind_rel_root(k)}")
            self.assertEqual(kinds[k]["proj_rel"], webui.proj_rel_dir(k))
        self.assertTrue(st["kind_roots"]["zcode"])          # 目录存在 → 界面上露出
        self.assertFalse(st["kind_roots"]["workbuddy"])     # 没这个目录 → 不占版面
        self.assertTrue(kinds["claude"]["always"])          # claude/codex 一直显示

    def test_page_has_labels_for_every_kind(self):
        for k in webui.KINDS:
            for key in (f"pill_{k}", f"cc_{k}", f"radio_{k}"):
                self.assertIn(f"{key}:", webui.PAGE, f"缺少 {key} 文案(中英各一份)")
                self.assertEqual(webui.PAGE.count(f"{key}:"), 2, f"{key} 应中英各一份")

    def test_page_does_not_hardcode_kind_triples(self):
        # 前端一律从 S.kinds 取目录族;再出现写死的三件套就说明新增族会被漏掉
        for token in ('["claude","codex","agents"]', "GLOBAL_SKILL_DIRS"):
            self.assertNotIn(token, webui.PAGE, f"前端不应再写死 {token}")


class KindAliasTests(unittest.TestCase):
    """目录族的根被软链接到别处(2026-09-02 Mirasim 把 ~/.claude/skills 和 ~/.agents/skills 都指向
    ~/.mirasim/skills)时:要报出来,且不能在那一族上放链接——否则拨 Claude 会连带 Agents 一起亮。"""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(dir=TMP))
        self._old_roots = dict(webui.ROOTS)
        for k in webui.KINDS:
            webui.ROOTS[k] = self.home / webui.kind_rel_root(k)
        self._made = []

    def tearDown(self):
        webui.ROOTS.update(self._old_roots)
        for name in self._made:
            shutil.rmtree(webui.LIB / name, ignore_errors=True)
            webui.set_origin(name, None)

    def make_skill(self, name):
        d = webui.LIB / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: 测试\n---\n正文\n")
        self._made.append(name)

    def test_real_dirs_have_no_alias(self):
        for k in ("claude", "codex"):
            webui.ROOTS[k].mkdir(parents=True)
        self.assertEqual(webui.kind_aliases(), {})

    def test_two_kinds_symlinked_to_one_dir_are_reported_and_toggle_refused(self):
        shared = self.home / ".other/skills"
        shared.mkdir(parents=True)
        for k in ("claude", "agents"):
            webui.ROOTS[k].parent.mkdir(parents=True)
            os.symlink(shared, webui.ROOTS[k])
        webui.ROOTS["codex"].mkdir(parents=True)
        aliases = webui.kind_aliases()
        self.assertEqual(sorted(aliases), ["agents", "claude"])
        self.assertEqual(aliases["claude"]["same_as"], ["agents"])
        self.assertEqual(aliases["claude"]["resolved"], os.path.realpath(shared))
        self.make_skill("alias-skill")
        r = webui.op_toggle({"target": "claude", "skill": "alias-skill", "on": True})
        self.assertFalse(r["ok"], r)
        self.assertFalse((shared / "alias-skill").exists(), "拒绝之后不能真的放了链接")
        # 没被接管的族照常能用
        r = webui.op_toggle({"target": "codex", "skill": "alias-skill", "on": True})
        self.assertTrue(r["ok"], r)
        st = webui.api_state()
        kinds = [w["target"] for w in st["warnings"] if w["kind"] == "aliased"]
        self.assertEqual(sorted(kinds), ["agents", "claude"])
        self.assertEqual(st["kind_aliases"]["agents"]["same_as"], ["claude"])

    def test_single_kind_symlinked_outside_its_home_is_reported(self):
        elsewhere = self.home / ".vendor-tool/skills"
        elsewhere.mkdir(parents=True)
        webui.ROOTS["claude"].parent.mkdir(parents=True)
        os.symlink(elsewhere, webui.ROOTS["claude"])
        aliases = webui.kind_aliases()
        self.assertEqual(list(aliases), ["claude"])
        self.assertEqual(aliases["claude"]["same_as"], [])

    def test_symlink_inside_own_home_is_fine(self):
        # ~/.claude/skills -> ~/.claude/skills-real 这种自家内部的重定向不算接管
        real = self.home / ".claude/skills-real"
        real.mkdir(parents=True)
        os.symlink(real, webui.ROOTS["claude"])
        self.assertEqual(webui.kind_aliases(), {})

    def test_internal_symlink_under_multilevel_antigravity_home_is_fine(self):
        # ~/.gemini/config/skills -> ~/.gemini/skills-real 仍在 ~/.gemini 自家目录内,不算外部接管
        real = self.home / ".gemini/skills-real"
        real.mkdir(parents=True)
        webui.ROOTS["antigravity"].parent.mkdir(parents=True)
        os.symlink(real, webui.ROOTS["antigravity"])
        self.assertEqual(webui.kind_aliases(), {})
        self.make_skill("agy-internal-ok")
        r = webui.op_toggle({"target": "antigravity", "skill": "agy-internal-ok", "on": True})
        self.assertTrue(r["ok"], r)
        self.assertIsNotNone(webui.read_link(webui.ROOTS["antigravity"] / "agy-internal-ok"))

    def test_parent_tool_dir_symlink_hijack_is_detected(self):
        # ~/.claude 整目录是指向 ~/.mirasim 的软链接时,也必须识别为外部接管并拒绝开关
        mirasim_skills = self.home / ".mirasim/skills"
        mirasim_skills.mkdir(parents=True)
        os.symlink(self.home / ".mirasim", self.home / ".claude")
        aliases = webui.kind_aliases()
        self.assertEqual(list(aliases), ["claude"])
        self.assertEqual(aliases["claude"]["resolved"], os.path.realpath(mirasim_skills))
        self.make_skill("hijack-parent-skill")
        r = webui.op_toggle({"target": "claude", "skill": "hijack-parent-skill", "on": True})
        self.assertFalse(r["ok"], r)

        # 多层路径中间层被劫持(~/.gemini/config -> ~/.other/config)同样能检出
        other_skills = self.home / ".other/config/skills"
        other_skills.mkdir(parents=True)
        (self.home / ".gemini").mkdir(parents=True)
        os.symlink(self.home / ".other/config", self.home / ".gemini/config")
        aliases2 = webui.kind_aliases()
        self.assertIn("antigravity", aliases2)


class AdoptBoundaryTests(unittest.TestCase):
    """收编边界回归测试:外部包锁(.skill-lock.json)、工具托管注释标记、项目自身 Git 跟踪技能均不误报也不误移。"""

    @classmethod
    def setUpClass(cls):
        webui.ensure_hub()

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(dir=TMP)).resolve()
        self.home = self.work / "home"
        self.home.mkdir(parents=True)
        self._old_roots = dict(webui.ROOTS)
        self._old_targets = webui.TARGETS_FILE.read_text() if webui.TARGETS_FILE.exists() else None
        for k in webui.KINDS:
            webui.ROOTS[k] = self.home / webui.kind_rel_root(k)
        webui.TARGETS_FILE.write_text("")
        self._made = []

    def tearDown(self):
        webui.ROOTS.update(self._old_roots)
        if self._old_targets is None:
            webui.TARGETS_FILE.unlink(missing_ok=True)
        else:
            webui.TARGETS_FILE.write_text(self._old_targets)
        for name in self._made:
            shutil.rmtree(webui.LIB / name, ignore_errors=True)
            webui.set_origin(name, None)

    @staticmethod
    def _git(args, cwd):
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)

    def _init_repo(self, path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        self._git(["init"], cwd=path)
        self._git(["config", "user.email", "dev@example.com"], cwd=path)
        self._git(["config", "user.name", "dev"], cwd=path)
        (path / "README.md").write_text("repo\n")
        self._git(["add", "README.md"], cwd=path)
        self._git(["commit", "-m", "init"], cwd=path)
        return path

    def test_skill_lock_json_excluded_from_adopt_scan_warnings_and_copied_on_import(self):
        agents_dir = webui.ROOTS["agents"]
        locked = agents_dir / "locked-pkg-skill"
        loose = agents_dir / "user-loose-skill"
        for d in (locked, loose):
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(f"---\nname: {d.name}\ndescription: demo\n---\nbody\n")
        (agents_dir.parent / ".skill-lock.json").write_text(
            json.dumps({"version": 3, "skills": {"locked-pkg-skill": {"source": "org/skills"}}})
        )

        self.assertFalse(webui.adoptable(locked))
        self.assertTrue(webui.adoptable(loose))

        st = webui.api_state()
        unmanaged = [w for w in st["warnings"] if w["kind"] == "unmanaged" and w["target"] == "agents"]
        self.assertEqual(len(unmanaged), 1)
        self.assertEqual(unmanaged[0]["names"], ["user-loose-skill"])

        found_names = [f["name"] for f in webui.op_scan_local({"scope": "global"})["found"]]
        self.assertIn("user-loose-skill", found_names)
        self.assertNotIn("locked-pkg-skill", found_names)

        r_zh = webui.op_adopt({"path": str(locked), "_lang": "zh"})
        self.assertFalse(r_zh["ok"])
        self.assertIn("外部工具维护", r_zh["out"])
        r_en = webui.op_adopt({"path": str(locked), "_lang": "en"})
        self.assertFalse(r_en["ok"])
        self.assertIn("managed by another tool", r_en["out"])
        self.assertIsNone(webui.read_link(locked), "拒绝收编后原目录绝不能变成软链接")

        probe = webui.op_import({"path": str(agents_dir), "probe": True})
        self.assertTrue(probe["ok"], probe)
        by_name = {x["name"]: x["willAdopt"] for x in probe["found"]}
        self.assertFalse(by_name["locked-pkg-skill"])
        self.assertTrue(by_name["user-loose-skill"])

        self._made.append("locked-pkg-skill")
        imp = webui.op_import({"paths": [str(locked)]})
        self.assertTrue(imp["ok"], imp)
        self.assertTrue((webui.LIB / "locked-pkg-skill" / "SKILL.md").is_file())
        self.assertIsNone(webui.read_link(locked), "外部锁管理的技能导入时必须走复制,原目录保持不动")
        self.assertTrue((locked / "SKILL.md").is_file())

        # 损坏或结构异常的 .skill-lock.json 不应崩溃,也不误拦普通技能
        (agents_dir.parent / ".skill-lock.json").write_text("{broken json")
        self.assertTrue(webui.adoptable(locked))

    def test_managed_marker_excluded_from_adopt_scan_warnings_and_copied_on_import(self):
        agents_dir = webui.ROOTS["agents"]
        routed = agents_dir / "router-managed-skill"
        normal = agents_dir / "plain-comment-skill"
        routed.mkdir(parents=True)
        normal.mkdir(parents=True)
        (routed / "SKILL.md").write_text(
            "---\nname: router-managed-skill\ndescription: auto\n---\n"
            "<!-- my_tool.v2-managed: routing-skill -->\n\n# Managed\n"
        )
        (normal / "SKILL.md").write_text(
            "---\nname: plain-comment-skill\ndescription: manual\n---\n"
            "<!-- regular author comment -->\n\n# Manual\n"
        )

        self.assertFalse(webui.adoptable(routed))
        self.assertTrue(webui.adoptable(normal))

        st = webui.api_state()
        unmanaged = [w for w in st["warnings"] if w["kind"] == "unmanaged" and w["target"] == "agents"]
        self.assertEqual(len(unmanaged), 1)
        self.assertEqual(unmanaged[0]["names"], ["plain-comment-skill"])

        found_names = [f["name"] for f in webui.op_scan_local({"scope": "global"})["found"]]
        self.assertEqual(found_names, ["plain-comment-skill"])

        refused = webui.op_adopt({"path": str(routed), "_lang": "zh"})
        self.assertFalse(refused["ok"])
        self.assertIn("外部工具维护", refused["out"])

        probe = webui.op_import({"path": str(routed), "probe": True})
        self.assertFalse(probe["found"][0]["willAdopt"])

        self._made.append("router-managed-skill")
        imp = webui.op_import({"paths": [str(routed)]})
        self.assertTrue(imp["ok"], imp)
        self.assertTrue((webui.LIB / "router-managed-skill" / "SKILL.md").is_file())
        self.assertIsNone(webui.read_link(routed))

    def test_git_tracked_project_skill_protected_while_untracked_draft_remains_adoptable(self):
        repo = self._init_repo(self.work / "team-project")
        team_skill = repo / ".agents" / "skills" / "team-skill"
        team_skill.mkdir(parents=True)
        (team_skill / "SKILL.md").write_text("---\nname: team-skill\ndescription: committed\n---\nbody\n")
        self._git(["add", ".agents/skills/team-skill/SKILL.md"], cwd=repo)
        self._git(["commit", "-m", "add team skill"], cwd=repo)

        webui.register_target(str(repo))

        # 1) 已入项目 Git 的技能:不告警、不进扫描、拒绝收编、导入时走复制、无本库技能时可被 clean_targets 清理
        self.assertFalse(webui.adoptable(team_skill))
        st = webui.api_state()
        proj_warnings = [w for w in st["warnings"] if str(repo) in w["target"]]
        self.assertEqual(proj_warnings, [])
        self.assertEqual(webui.op_scan_local({"scope": "project"})["found"], [])

        r_zh = webui.op_adopt({"path": str(team_skill), "_lang": "zh"})
        self.assertFalse(r_zh["ok"])
        self.assertIn("Git 版本控制", r_zh["out"])
        r_en = webui.op_adopt({"path": str(team_skill), "_lang": "en"})
        self.assertFalse(r_en["ok"])
        self.assertIn("tracked by the project's own Git repository", r_en["out"])
        self.assertIsNone(webui.read_link(team_skill))
        self.assertEqual(self._git(["status", "--porcelain"], cwd=repo).stdout.strip(), "")

        probe = webui.op_import({"path": str(team_skill), "probe": True})
        self.assertTrue(probe["ok"], probe)
        self.assertFalse(probe["found"][0]["willAdopt"])

        self._made.append("team-skill")
        imp = webui.op_import({"paths": [str(team_skill)]})
        self.assertTrue(imp["ok"], imp)
        self.assertTrue((webui.LIB / "team-skill" / "SKILL.md").is_file())
        self.assertIsNone(webui.read_link(team_skill), "Git 跟踪技能导入时只能复制,绝不能把原目录移成软链接")
        self.assertEqual(webui.entry_state(team_skill, "team-skill"), "local-dir")
        # 即使库内副本改了内容或删除,也不应报 diverged,更绝不能删掉项目仓库里的受控目录
        (webui.LIB / "team-skill" / "SKILL.md").write_text("---\nname: team-skill\ndescription: forked\n---\nchanged\n")
        st_after = webui.api_state()
        self.assertEqual(st_after["divergences"], [])
        self.assertEqual([w for w in st_after["warnings"] if str(repo) in w["target"]], [])

        removed = webui.clean_targets()
        self.assertEqual(removed, [str(repo)])
        self.assertEqual(webui.read_targets(), [])
        webui.register_target(str(repo))
        del_r = webui.op_delete({"name": "team-skill"})
        self.assertTrue(del_r["ok"], del_r)
        self.assertTrue((team_skill / "SKILL.md").is_file(), "删除库内快照绝不能误删项目 Git 跟踪目录")
        webui.clean_targets()
        self.assertEqual(webui.read_targets(), [])
        self.assertEqual(self._git(["status", "--porcelain"], cwd=repo).stdout.strip(), "")

        # 2) 同一 Git 仓库下尚未 git add 的新写草稿技能:仍可正常扫描、保留与收编
        draft_skill = repo / ".agents" / "skills" / "draft-skill"
        draft_skill.mkdir(parents=True)
        (draft_skill / "SKILL.md").write_text("---\nname: draft-skill\ndescription: local draft\n---\nbody\n")
        webui.register_target(str(repo))

        self.assertTrue(webui.adoptable(draft_skill))
        found = webui.op_scan_local({"scope": "project"})["found"]
        self.assertEqual([f["name"] for f in found], ["draft-skill"])
        self.assertEqual(webui.clean_targets(), [])
        self.assertEqual(webui.read_targets(), [str(repo)])

        self._made.append("draft-skill")
        adopted = webui.op_adopt({"path": str(draft_skill)})
        self.assertTrue(adopted["ok"], adopted)
        self.assertTrue((webui.LIB / "draft-skill" / "SKILL.md").is_file())
        self.assertIsNotNone(webui.read_link(draft_skill))
        self.assertEqual(self._git(["status", "--porcelain"], cwd=repo).stdout.strip(), "",
                         "收编草稿技能后软链接自动进 info/exclude,且 team-skill 完好无损")

    def test_global_dotfiles_git_and_parent_git_untracked_dirs_do_not_misfire(self):
        # 1) 家目录自身是 dotfiles git 仓库时,全局技能仍允许收编(只拦项目级仓库)
        self._init_repo(self.home)
        global_skill = webui.ROOTS["claude"] / "dotfile-global-skill"
        global_skill.mkdir(parents=True)
        (global_skill / "SKILL.md").write_text("---\nname: dotfile-global-skill\ndescription: g\n---\n")
        self._git(["add", ".claude/skills/dotfile-global-skill/SKILL.md"], cwd=self.home)
        self._git(["commit", "-m", "track global dotfile skill"], cwd=self.home)
        self.assertFalse(webui._tracked_by_project_git(global_skill))
        self.assertTrue(webui.adoptable(global_skill))

        # 2) 父目录是 git 仓库,但内部新建未跟踪的子目录项目技能仍应可收编
        parent_repo = self._init_repo(self.work / "outer-repo")
        nested_skill = parent_repo / "sandbox" / "app" / ".claude" / "skills" / "nested-draft"
        nested_skill.mkdir(parents=True)
        (nested_skill / "SKILL.md").write_text("---\nname: nested-draft\ndescription: n\n---\n")
        self.assertFalse(webui._tracked_by_project_git(nested_skill))
        self.assertTrue(webui.adoptable(nested_skill))


if __name__ == "__main__":
    unittest.main()
