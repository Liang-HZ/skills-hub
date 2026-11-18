# 项目级技能自动写入 <common_git>/info/exclude 的零污染护栏回归测试。
# 运行:  python3 -m unittest discover -s tests -v
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="hub-exclude-test-"))
os.environ.setdefault("SKILLS_HUB_ROOT", str(TMP / "hub"))

sys.path.insert(0, str(REPO))
import webui  # noqa: E402


def git_run(args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)


class ProjectGitExcludeTests(unittest.TestCase):
    """验证开启/收编/关闭项目级技能时,自动维护 .git/info/exclude,不碰 .gitignore,且 git status 始终干净。"""

    @classmethod
    def setUpClass(cls):
        webui.ensure_hub()

    def setUp(self):
        self.work = Path(tempfile.mkdtemp(dir=TMP)).resolve()
        self._old_roots = dict(webui.ROOTS)
        self._old_targets = webui.TARGETS_FILE.read_text() if webui.TARGETS_FILE.exists() else None
        for k in webui.KINDS:
            webui.ROOTS[k] = self.work / "home" / webui.kind_rel_root(k)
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

    def make_skill(self, name):
        d = webui.LIB / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: test\n---\nbody\n")
        self._made.append(name)
        return d

    def init_repo(self, path: Path) -> Path:
        path.mkdir(parents=True, exist_ok=True)
        git_run(["init"], cwd=path)
        git_run(["config", "user.email", "t@example.com"], cwd=path)
        git_run(["config", "user.name", "t"], cwd=path)
        (path / "README.md").write_text("hi\n")
        git_run(["add", "README.md"], cwd=path)
        git_run(["commit", "-m", "init"], cwd=path)
        return path

    def test_repo_root_enable_and_disable_keeps_git_status_clean(self):
        repo = self.init_repo(self.work / "repo")
        excl = repo / ".git" / "info" / "exclude"
        excl.write_text("# existing user rule\n*.tmp\n")
        self.make_skill("proj-only-skill")

        r = webui.op_toggle({"target": f"{repo}::agents", "skill": "proj-only-skill", "on": True})
        self.assertTrue(r["ok"], r)
        self.assertTrue((repo / ".agents" / "skills" / "proj-only-skill").is_symlink())
        self.assertFalse((repo / ".gitignore").exists(), "绝不触碰或创建项目的 .gitignore")

        st = git_run(["status", "--porcelain"], cwd=repo).stdout.strip()
        self.assertEqual(st, "", f"项目放置软链后 git status 必须完全干净,实际: {st!r}")
        text = excl.read_text()
        self.assertIn("*.tmp", text)
        self.assertIn("/.agents/skills/proj-only-skill", text)

        # 关闭后:空目录与 info/exclude 标记块一并清理,只保留原有规则
        r2 = webui.op_toggle({"target": f"{repo}::agents", "skill": "proj-only-skill", "on": False})
        self.assertTrue(r2["ok"], r2)
        self.assertFalse((repo / ".agents").exists())
        after = excl.read_text()
        self.assertIn("*.tmp", after)
        self.assertNotIn("skills-hub", after)
        self.assertNotIn("proj-only-skill", after)

    def test_subdir_project_and_linked_worktree_excluded(self):
        repo = self.init_repo(self.work / "monorepo")
        sub = repo / "packages" / "subapp"
        sub.mkdir(parents=True)
        (sub / "index.js").write_text("export default 1;\n")
        git_run(["add", "packages/subapp/index.js"], cwd=repo)
        git_run(["commit", "-m", "add subapp"], cwd=repo)

        wt = self.work / "monorepo-wt"
        git_run(["worktree", "add", "-b", "feat-wt", str(wt)], cwd=repo)
        self.make_skill("wt-skill")

        r = webui.op_toggle({"target": f"{wt / 'packages' / 'subapp'}::claude", "skill": "wt-skill", "on": True})
        self.assertTrue(r["ok"], r)
        st = git_run(["status", "--porcelain"], cwd=wt).stdout.strip()
        self.assertEqual(st, "", f"worktree 子项目放置软链后 git status 必须干净,实际: {st!r}")
        common_excl = (repo / ".git" / "info" / "exclude").read_text()
        self.assertIn("/packages/subapp/.claude/skills/wt-skill", common_excl)

        webui.op_toggle({"target": f"{wt / 'packages' / 'subapp'}::claude", "skill": "wt-skill", "on": False})
        self.assertNotIn("wt-skill", (repo / ".git" / "info" / "exclude").read_text())

    def test_non_git_folder_works_without_creating_git(self):
        plain = self.work / "plain-folder"
        plain.mkdir()
        self.make_skill("plain-skill")
        r = webui.op_toggle({"target": f"{plain}::qoder", "skill": "plain-skill", "on": True})
        self.assertTrue(r["ok"], r)
        self.assertFalse((plain / ".git").exists())
        self.assertTrue((plain / ".qoder" / "skills" / "plain-skill").is_symlink())

    def test_glob_metacharacters_and_trailing_space_keep_git_status_clean(self):
        # Next.js / SvelteKit 动态路由目录(apps/[locale])及 * / ? / 末尾空格路径
        repo = self.init_repo(self.work / "nextjs-monorepo")
        self.make_skill("route-skill")

        subdirs = [
            repo / "apps" / "[locale]",
            repo / "packages" / "star*pkg",
            repo / "packages" / "q?pkg",
            repo / "packages" / "trail ",
        ]
        for sub in subdirs:
            sub.mkdir(parents=True, exist_ok=True)
            r = webui.op_toggle({"target": f"{sub}::claude", "skill": "route-skill", "on": True})
            self.assertTrue(r["ok"], r)

        # 再模拟条目自身带末尾空格的受管软链
        space_entry = repo / "apps" / "[locale]" / ".claude" / "skills" / "route-skill "
        os.symlink(webui.LIB / "route-skill", space_entry)
        webui.sync_project_git_exclude(repo / "apps" / "[locale]")

        excl_text = (repo / ".git" / "info" / "exclude").read_text()
        self.assertIn(r"/apps/\[locale\]/.claude/skills/route-skill", excl_text)
        st = git_run(["status", "--porcelain"], cwd=repo).stdout.strip()
        self.assertEqual(st, "", f"含 [locale]/*/ ?/空格 的子项目 git status 必须完全干净,实际: {st!r}")

        space_entry.unlink()
        for sub in subdirs:
            webui.op_toggle({"target": f"{sub}::claude", "skill": "route-skill", "on": False})
        self.assertNotIn("route-skill", (repo / ".git" / "info" / "exclude").read_text())

    def test_clean_targets_cleans_deleted_subproject_exclude_and_preserves_unmanaged(self):
        repo = self.init_repo(self.work / "clean-monorepo")
        sub_managed = repo / "packages" / "subapp"
        sub_unmanaged = repo / "packages" / "unmanaged-app"
        sub_empty = repo / "packages" / "empty-app"
        for d in (sub_managed, sub_unmanaged, sub_empty):
            d.mkdir(parents=True)

        self.make_skill("clean-sub-skill")
        webui.TARGETS_FILE.write_text("")
        r = webui.op_toggle({"target": f"{sub_managed}::claude", "skill": "clean-sub-skill", "on": True})
        self.assertTrue(r["ok"], r)
        self.assertIn("subapp", (repo / ".git" / "info" / "exclude").read_text())

        # 未入库散装技能(如 .agents/skills/local-draft/SKILL.md,尚未纳入项目 Git)所在的已登记项目应被保留
        unmanaged_skill = sub_unmanaged / ".agents" / "skills" / "local-draft"
        unmanaged_skill.mkdir(parents=True)
        (unmanaged_skill / "SKILL.md").write_text("---\nname: local-draft\ndescription: local\n---\n")
        webui.register_target(str(sub_unmanaged))
        webui.register_target(str(sub_empty))

        # 子项目目录整个被删除后,clean_targets 仍须把父仓库 info/exclude 里的孤儿块清干净
        shutil.rmtree(sub_managed)
        removed = webui.clean_targets()

        self.assertIn(str(sub_managed), removed)
        self.assertIn(str(sub_empty), removed)
        self.assertEqual(webui.read_targets(), [str(sub_unmanaged)])
        excl_after = (repo / ".git" / "info" / "exclude").read_text()
        self.assertNotIn("subapp", excl_after)
        self.assertNotIn("skills-hub", excl_after)

    def test_cleanup_target_dirs_resolves_tmp_and_symlink_paths(self):
        self.make_skill("sym-cleanup-skill")
        webui.TARGETS_FILE.write_text("")

        # 1) 显式目录软链接(跨平台稳定复现)
        real_proj = self.init_repo(self.work / "real-proj")
        sym_proj = self.work.parent / f"{self.work.name}-proj-link"
        os.symlink(real_proj, sym_proj)
        try:
            r_on = webui.op_toggle({"target": f"{sym_proj}::antigravity", "skill": "sym-cleanup-skill", "on": True})
            self.assertTrue(r_on["ok"], r_on)
            self.assertIn(str(real_proj), webui.read_targets())

            r_off = webui.op_toggle({"target": f"{sym_proj}::antigravity", "skill": "sym-cleanup-skill", "on": False})
            self.assertTrue(r_off["ok"], r_off)
            self.assertNotIn(str(real_proj), webui.read_targets())
            self.assertNotIn(str(sym_proj), webui.read_targets())
            self.assertFalse((real_proj / ".agent").exists())
        finally:
            if sym_proj.is_symlink():
                sym_proj.unlink()

        # 2) macOS /tmp -> /private/tmp 真实场景验证
        tmp_root = Path("/tmp")
        if tmp_root.is_dir() and tmp_root.resolve() != tmp_root:
            raw_tmp_proj = Path(tempfile.mkdtemp(dir="/tmp", prefix="hub-tmp-clean-"))
            resolved_tmp_proj = raw_tmp_proj.resolve()
            try:
                self.assertNotEqual(str(raw_tmp_proj), str(resolved_tmp_proj))
                webui.op_toggle({"target": f"{raw_tmp_proj}::claude", "skill": "sym-cleanup-skill", "on": True})
                self.assertIn(str(resolved_tmp_proj), webui.read_targets())
                webui.op_toggle({"target": f"{raw_tmp_proj}::claude", "skill": "sym-cleanup-skill", "on": False})
                self.assertNotIn(str(resolved_tmp_proj), webui.read_targets())
                self.assertFalse((resolved_tmp_proj / ".claude").exists())
            finally:
                shutil.rmtree(resolved_tmp_proj, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
