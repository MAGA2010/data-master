"""Analysis scope must be proven, not claimed.

Gate 1 fails unless the unit, group and outcomes were all declared by the
user, and `state.json` is the proof of what was declared. These tests pin the
three ways that contract leaked:

  - with the run ledger present, an edited `inferential.json` that claims a
    confirmatory question is caught as a provenance mismatch;
  - with the ledger absent, the same edit used to be *accepted*: the audit
    trusted the mutable analysis field whenever it existed, so two edited
    fields and one line of report text turned an exploratory run
    SUBMISSION-READY. It now reports the scope as unverifiable;
  - the template the exploratory report points at was never written when
    cleaning raised no hold, and when it did exist its run block could not be
    filled as instructed: the reader crashed on the `{value, why, required}`
    shape with "unhashable type: 'dict'".

The methods are numbered because they share one pipeline run: the last one
upgrades that run from exploratory to confirmatory, so everything that needs
the exploratory state has to come first.

Run: python tests/test_scope_provenance.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "examples" / "independent_groups" / "measurements.csv"
LEDGER = ("state.json", "route.json", "preflight.json")   # absent from a clean checkout
LABEL = "**Analysis scope: EXPLORATORY — NOT CONFIRMATORY.**\n\n"
CLAIM = {"scope": "confirmatory", "confirmatory_ready": True,
         "selection": {"group": "user", "outcomes": "user", "independent_unit": "user"},
         "missing_declarations": []}


class ScopeProvenance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.base = Path(cls.temp.name)
        cls.exploratory = cls.base / "exploratory"
        # nothing declared: the pipeline selects the group and outcomes itself
        cls.run_pipeline("--in", RAW, "--out", cls.exploratory, "--title", "scope probe")

    @classmethod
    def run_pipeline(cls, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "run_pipeline.py"), *map(str, args)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1"}, timeout=400)

    def audit(self, outdir: Path):
        """Re-run the audit. Rewrites a hashed artifact: use on copies, or accept
        that `verify` will afterwards report the audit evidence as changed."""
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "final_audit.py"),
             "--outdir", str(outdir), "--journal", "nature"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1"}, timeout=120)
        doc = json.loads((outdir / "audit" / "final_audit.json").read_text(encoding="utf-8"))
        return proc.returncode, doc["verdict"], next(g for g in doc["gates"] if g["gate"] == 1)

    @staticmethod
    def read_audit(outdir: Path):
        """The verdict the pipeline's own audit stage wrote, without touching it."""
        doc = json.loads((outdir / "audit" / "final_audit.json").read_text(encoding="utf-8"))
        return doc["verdict"], next(g for g in doc["gates"] if g["gate"] == 1)

    def copy(self, name: str, with_ledger: bool) -> Path:
        d = self.base / name
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(self.exploratory, d,
                        ignore=None if with_ledger else shutil.ignore_patterns(*LEDGER))
        return d

    @staticmethod
    def launder(d: Path) -> None:
        """Present an exploratory run as confirmatory using only mutable files."""
        inf = d / "analysis" / "inferential.json"
        doc = json.loads(inf.read_text(encoding="utf-8"))
        doc["analysis_question"] = dict(CLAIM)
        doc["unit_of_analysis"] = dict(doc.get("unit_of_analysis") or {},
                                       unit_key="subject", note="unit declared by the user")
        inf.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        report = d / "report.md"
        report.write_text(LABEL + report.read_text(encoding="utf-8"), encoding="utf-8")

    def question(self, outdir: Path):
        return json.loads((outdir / "analysis" / "inferential.json")
                          .read_text(encoding="utf-8"))["analysis_question"]

    # ---- the ordinary path is judged, never called unverifiable ---------------
    def test_01_exploratory_run_is_labelled_and_fails_gate_1(self):
        self.assertEqual(self.question(self.exploratory)["scope"], "exploratory")
        # a copy: the shared run is verified at the end and must keep its hashes
        code, verdict, gate1 = self.audit(self.copy("exploratory-audited", with_ledger=True))
        self.assertEqual((code, verdict, gate1["status"]), (1, "NOT SUBMISSION-READY", "FAIL"))
        text = " ".join(gate1["issues"])
        self.assertIn("confirmatory declarations are missing", text)
        self.assertNotIn("cannot be verified", text,
                         "a run with its ledger present must be judged on its merits")

    # ---- the guard holds when the ledger is present ---------------------------
    def test_02_edited_claim_is_caught_with_the_ledger_present(self):
        d = self.copy("laundered-with-ledger", with_ledger=True)
        self.launder(d)
        code, verdict, gate1 = self.audit(d)
        self.assertEqual((code, verdict, gate1["status"]), (1, "NOT SUBMISSION-READY", "FAIL"))
        self.assertTrue(any("disagrees with state.json" in i for i in gate1["issues"]),
                        gate1["issues"])

    # ---- the hole: the same edit without the ledger ---------------------------
    def test_03_edited_claim_without_the_ledger_is_not_accepted(self):
        d = self.copy("laundered-no-ledger", with_ledger=False)
        self.launder(d)
        code, verdict, gate1 = self.audit(d)
        # before the fix this was (0, "SUBMISSION-READY", "PASS")
        self.assertEqual((code, verdict, gate1["status"]), (1, "NOT SUBMISSION-READY", "FAIL"))
        issues = gate1["issues"]
        self.assertTrue(any("cannot be verified" in i and "state.json" in i for i in issues), issues)
        self.assertTrue(any("confirmatory" in i for i in issues),
                        "the audit must say what the uncorroborated claim was")
        # there is no ledger here, so nothing can disagree with one
        self.assertFalse(any("disagrees with state.json" in i for i in issues), issues)
        self.assertFalse(any("declarations are missing" in i for i in issues),
                         "'missing' is a claim about the run this directory cannot support")
        self.assertIn("state.json", gate1["fix"])

    # ---- a genuine confirmatory run shared without its ledger -----------------
    def test_04_genuine_run_without_ledger_says_so_and_names_the_fix(self):
        out = self.base / "confirmatory"
        self.run_pipeline("--in", RAW, "--out", out, "--title", "declared", "--group", "arm",
                          "--unit-key", "subject", "--outcomes", "response")
        self.assertEqual(self.audit(out)[:2], (0, "SUBMISSION-READY"))
        shared = self.base / "confirmatory-shared"
        if shared.exists():
            shutil.rmtree(shared)
        shutil.copytree(out, shared, ignore=shutil.ignore_patterns(*LEDGER))
        code, verdict, gate1 = self.audit(shared)
        # indistinguishable from the laundered case on purpose: without the
        # ledger the audit cannot tell them apart, and it says so
        self.assertEqual((code, verdict, gate1["status"]), (1, "NOT SUBMISSION-READY", "FAIL"))
        self.assertTrue(any("cannot be verified" in i for i in gate1["issues"]))

    def test_05_wrong_column_in_the_run_block_is_rejected_not_crashed(self):
        # covariates is undeclared in this run, so the value is validated; a key
        # the user already supplied on the command line is deliberately skipped
        bad = self.base / "bad-answers.json"
        bad.write_text(json.dumps({
            "decisions": [],
            "run": {"covariates": {"value": "not_a_column", "why": "", "required": True}}}),
            encoding="utf-8")
        proc = self.run_pipeline("--resume", self.base / "confirmatory" / "state.json",
                                 "--answers", bad)
        self.assertEqual(proc.returncode, 2, proc.stdout[-400:] + proc.stderr[-400:])
        self.assertIn("names unknown column(s): not_a_column", proc.stderr)

    # ---- the template the report points at must exist and work ----------------
    def test_06_template_exists_and_can_be_filled_as_instructed(self):
        tpl = self.exploratory / "answers.template.json"
        self.assertTrue(tpl.is_file(),
                        "the exploratory report tells the reader to declare the question "
                        "in answers.template.json; the run must write it")
        self.assertIn("answers.template.json",
                      (self.exploratory / "report.md").read_text(encoding="utf-8"))
        doc = json.loads(tpl.read_text(encoding="utf-8"))
        self.assertEqual(doc["decisions"], [], "a clean dataset raises no cleaning hold")
        for field in ("unit_key", "group", "outcomes"):
            self.assertIsNone(doc["run"][field]["value"])
            self.assertTrue(doc["run"][field]["required"])

        # resubmitting it untouched is the documented no-op for blank entries
        proc = self.run_pipeline("--resume", self.exploratory / "state.json", "--answers", tpl)
        self.assertEqual(proc.returncode, 0, proc.stdout[-600:] + proc.stderr[-600:])
        self.assertNotIn("pipeline failed", proc.stdout)
        self.assertEqual(self.read_audit(self.exploratory)[0], "NOT SUBMISSION-READY")

        # filling it as its instructions describe upgrades the scope
        doc["run"]["unit_key"]["value"] = "subject"
        doc["run"]["group"]["value"] = "arm"
        doc["run"]["outcomes"]["value"] = ["response"]
        answers = self.exploratory / "answers.json"
        answers.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        proc = self.run_pipeline("--resume", self.exploratory / "state.json",
                                 "--answers", answers)
        self.assertEqual(proc.returncode, 0, proc.stdout[-600:] + proc.stderr[-600:])
        question = self.question(self.exploratory)
        self.assertEqual(question["scope"], "confirmatory")
        self.assertEqual(set(question["selection"].values()), {"user"})
        verdict, gate1 = self.read_audit(self.exploratory)
        self.assertEqual((verdict, gate1["status"]), ("SUBMISSION-READY", "PASS"))
        # read the pipeline's own audit above rather than re-running it: the
        # audit file is hashed evidence, and this is what a resumed run must
        # still be after the question is declared
        verified = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "verify_artifacts.py"),
             "--outdir", str(self.exploratory), "--json"],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertTrue(json.loads(verified.stdout)["valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
