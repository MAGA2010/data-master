"""SQLite is a first-class, auditable single-table input."""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from dm_types import read_table, source_spec  # noqa: E402


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot(database: Path) -> dict:
    """Every file beside the database, by content and size."""
    return {p.name: (_digest(p), p.stat().st_size)
            for p in sorted(database.parent.iterdir())}


def _hand_over_logged_database(root: Path) -> Path:
    """A database copied while the application writing it was still open.

    Nothing has checkpointed the write-ahead log, so the rows exist only in
    the -wal file. This is what a database looks like when it is copied off a
    running system instead of exported, and it belongs to whoever handed it
    over: reading it must not fold the log into the file or remove it.
    """
    live = root / "live.sqlite"
    writer = sqlite3.connect(live)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE measurements (subject TEXT, response REAL)")
        writer.executemany("INSERT INTO measurements VALUES (?, ?)",
                           [("S%03d" % i, i * 0.5) for i in range(200)])
        writer.commit()
        # spaces, non-ASCII text and both URI delimiters in the directory name
        handed = root / "hand ed 数据 #100%25"
        handed.mkdir()
        for suffix in ("", "-wal"):
            shutil.copy(str(live) + suffix, handed / ("study.sqlite" + suffix))
    finally:
        writer.close()
    return handed / "study.sqlite"


def _closed_wal_database(path: Path) -> None:
    """A write-ahead-log database whose writer shut down properly: no log remains."""
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE measurements (subject TEXT, response REAL)")
        conn.executemany("INSERT INTO measurements VALUES (?, ?)",
                         [("S%03d" % i, i * 0.5) for i in range(50)])
        conn.commit()
    finally:
        conn.close()


def _crashed_writer_database(root: Path) -> Path:
    """A database copied while a large transaction was spilling into it.

    The rollback journal beside it holds pages that the unfinished
    transaction had already replaced. Rolling that journal back is how
    SQLite recovers a crashed writer, and doing so rewrites the file.
    """
    live = root / "live.sqlite"
    writer = sqlite3.connect(live)
    try:
        writer.execute("CREATE TABLE measurements (subject TEXT)")
        writer.executemany("INSERT INTO measurements VALUES (?)",
                           [("S%03d" % i,) for i in range(200)])
        writer.commit()
        writer.execute("PRAGMA cache_size=1")
        writer.execute("BEGIN IMMEDIATE")
        writer.executemany("INSERT INTO measurements VALUES (?)",
                           [("X%04d" % i,) for i in range(3000)])
        crashed = root / "crashed"
        crashed.mkdir()
        for suffix in ("", "-journal"):
            shutil.copy(str(live) + suffix, crashed / ("study.sqlite" + suffix))
    finally:
        if writer.in_transaction:
            writer.execute("ROLLBACK")
        writer.close()
    return crashed / "study.sqlite"


def _assert_untouched(test: unittest.TestCase, database: Path, before: dict) -> None:
    after = _snapshot(database)
    for name, (digest, size) in before.items():
        test.assertIn(name, after, "reading removed %s" % name)
        test.assertEqual(after[name], (digest, size), "reading rewrote %s" % name)


class SQLiteInput(unittest.TestCase):
    def make_db(self, path: Path, extra_table: bool = False) -> None:
        conn = sqlite3.connect(path)
        try:
            conn.execute("CREATE TABLE measurements (subject TEXT, arm TEXT, response REAL)")
            conn.executemany(
                "INSERT INTO measurements VALUES (?, ?, ?)",
                [("001", "control", 1.0), ("002", "treated", 2.5)],
            )
            if extra_table:
                conn.execute("CREATE TABLE metadata (key TEXT, value TEXT)")
            conn.commit()
        finally:
            conn.close()

    def test_single_table_reads_with_declared_schema_and_routes_as_tabular(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "study.sqlite"
            route = Path(td) / "route.json"
            profile = Path(td) / "profile.json"
            self.make_db(db)

            frame = read_table(db)
            self.assertEqual(list(frame.columns), ["subject", "arm", "response"])
            self.assertEqual(frame["subject"].tolist(), ["001", "002"])
            self.assertEqual(source_spec(db)["read_mode"], "native")

            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "route_input.py"),
                 "--in", str(db), "--out", str(route)],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            doc = json.loads(route.read_text(encoding="utf-8"))
            self.assertEqual(doc["by_modality"], {"tabular": 1})
            self.assertEqual(doc["files"][0]["modality"], "tabular")

            profiled = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "profile_tabular.py"),
                 "--in", str(db), "--out", str(profile)],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
            self.assertEqual(profiled.returncode, 0, profiled.stdout + profiled.stderr)
            profile_doc = json.loads(profile.read_text(encoding="utf-8"))
            self.assertEqual(profile_doc["shape"], {"n_rows": 2, "n_cols": 3})

    def test_multiple_tables_fail_loudly_instead_of_picking_one(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "study.db"
            self.make_db(db, extra_table=True)
            with self.assertRaisesRegex(ValueError, "exactly one user table"):
                read_table(db)


class RawInputPreserved(unittest.TestCase):
    """Reading is reading: the database comes back exactly as it was handed over."""

    def test_database_and_write_ahead_log_are_left_as_found(self):
        with tempfile.TemporaryDirectory() as td:
            db = _hand_over_logged_database(Path(td))
            before = _snapshot(db)
            self.assertEqual(sorted(before), ["study.sqlite", "study.sqlite-wal"])

            frame = read_table(db)

            self.assertEqual(len(frame), 200, "the rows held in the log were not read")
            _assert_untouched(self, db, before)

    def test_a_closed_wal_database_is_read_without_leaving_files_beside_it(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "study.sqlite"
            _closed_wal_database(db)
            before = _snapshot(db)
            self.assertEqual(sorted(before), ["study.sqlite"])

            frame = read_table(db)

            self.assertEqual(len(frame), 50)
            self.assertEqual(_snapshot(db), before)

    def test_a_database_left_mid_transaction_is_refused_not_recovered(self):
        with tempfile.TemporaryDirectory() as td:
            db = _crashed_writer_database(Path(td))
            before = _snapshot(db)
            self.assertGreater(before["study.sqlite-journal"][1], 0, "no journal was captured")

            with self.assertRaisesRegex(ValueError,
                                        r"unfinished transaction journal .*\(study\.sqlite-journal\)"):
                read_table(db)

            self.assertEqual(_snapshot(db), before, "refusing the read changed the input")

    def test_a_missing_database_is_reported_not_created(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "study.sqlite"
            with self.assertRaises(sqlite3.OperationalError):
                read_table(missing)
            self.assertFalse(missing.exists(), "reading created an empty database")

    def test_standalone_replay_reads_the_same_rows_and_leaves_them_as_found(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            db = _hand_over_logged_database(root)
            before = _snapshot(db)
            cleaned = root / "cleaned"
            for cmd in (
                ["profile_tabular.py", "--in", str(db), "--out", str(root / "profile.json")],
                ["cleaning_plan.py", "--profile", str(root / "profile.json"),
                 "--out", str(root / "cleaning_plan.json")],
                ["execute_cleaning.py", "--in", str(db),
                 "--plan", str(root / "cleaning_plan.json"), "--out", str(cleaned)],
            ):
                proc = subprocess.run(
                    [sys.executable, str(ROOT / "scripts" / cmd[0])] + cmd[1:],
                    cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            _assert_untouched(self, db, before)

            replayed = root / "replayed.csv"
            proc = subprocess.run(
                [sys.executable, str(next(cleaned.glob("clean_*.py"))), str(replayed)],
                cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(replayed.read_bytes(), (cleaned / "cleaned.csv").read_bytes())
            _assert_untouched(self, db, before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
