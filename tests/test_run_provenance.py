"""What a run says about the code that produced it has to be true of the code.

The pipeline records whether the working tree was dirty. A run that writes its
outputs inside the repository makes `git status` non-empty all by itself, so a
report or lockfile written at the end of that run used to describe clean code
as "dirty" and tell readers the named commit does not reproduce it.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import pipeline_state as ps  # noqa: E402

GIT_IDENTITY = ["-c", "user.name=data-master test", "-c", "user.email=test@example.invalid"]


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *GIT_IDENTITY, *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    proc.check_returncode()
    return proc.stdout.strip()


class ProvenanceInsideARepository(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.repo = Path(cls._tmp.name) / "repo"
        cls.repo.mkdir()
        for name in ("scripts", "references"):
            shutil.copytree(ROOT / name, cls.repo / name,
                            ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("requirements.txt", "SKILL.md"):
            shutil.copy(ROOT / name, cls.repo / name)
        # As in any Python repository: bytecode caches are not working-tree changes.
        (cls.repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
        _git(cls.repo, "init", "-q")
        _git(cls.repo, "add", "-A")
        _git(cls.repo, "commit", "-q", "-m", "pipeline")
        cls.commit = _git(cls.repo, "rev-parse", "HEAD")

        cls.out = cls.repo / "runs" / "demo"      # inside the repository, not ignored
        cls.proc = subprocess.run(
            [sys.executable, "scripts/run_pipeline.py",
             "--in", str(ROOT / "examples" / "iris" / "iris_dirty.csv"),
             "--out", str(cls.out), "--title", "Provenance", "--export-lockfile"],
            cwd=cls.repo, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=900)

    def read(self, name: str) -> str:
        return (self.out / name).read_text(encoding="utf-8")

    def test_01_the_run_completed_with_outputs_inside_the_repository(self):
        self.assertIn(self.proc.returncode, (0, 1), self.proc.stdout + self.proc.stderr)
        self.assertTrue(_git(self.repo, "status", "--porcelain"), "outputs were not inside the repository")

    def test_02_ledger_report_and_lockfile_agree_that_the_code_is_clean(self):
        state = json.loads(self.read("state.json"))
        self.assertFalse(state["pipeline"]["git_dirty"], state["pipeline"])

        build = json.loads(self.read("report_build.json"))
        measured_for_the_report = build["environment"]["pipeline"]
        self.assertFalse(measured_for_the_report["git_dirty"], measured_for_the_report)
        self.assertEqual(measured_for_the_report["git_commit"], self.commit)

        report = self.read("report.md")
        self.assertIn("commit `%s`" % self.commit[:12], report)
        self.assertNotIn("working tree was dirty", report)

        self.assertEqual(self.read("lockfile.txt").splitlines()[2],
                         "# pipeline commit: %s" % self.commit)

    def test_03_the_report_names_the_lockfile_the_run_exports(self):
        self.assertIn("**Exact versions**: `lockfile.txt`", self.read("report.md"))
        self.assertTrue((self.out / "lockfile.txt").exists())

    def test_04_a_real_uncommitted_change_is_still_reported(self):
        clean = ps.pipeline_provenance(self.repo, exclude=self.out)
        self.assertFalse(clean["git_dirty"])
        self.assertEqual(clean["git_commit"], self.commit)
        self.assertNotIn("-dirty", clean["git_describe"] or "")

        script = self.repo / "scripts" / "run_pipeline.py"
        original = script.read_bytes()
        script.write_bytes(original + b"\n# uncommitted edit\n")
        try:
            dirty = ps.pipeline_provenance(self.repo, exclude=self.out)
        finally:
            script.write_bytes(original)

        self.assertTrue(dirty["git_dirty"])
        self.assertEqual(dirty["git_dirty_files"], 1)
        self.assertIn("dirty", dirty["git_describe"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
