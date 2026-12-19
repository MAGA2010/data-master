"""Small, dependency-free state store for the one-command pipeline.

The state file is intentionally a readable JSON ledger rather than an opaque
cache. It records the input fingerprint, the options used for the run, and the
evidence produced by each completed stage. A cold resume is allowed only when
the input fingerprint still matches.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import platform
import importlib.metadata
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

STATE_SCHEMA = "1.1"

STAGE_ORDER = [
    "input",
    "route",
    "preflight",
    "profile",
    "cleaning_plan",
    "cleaning_execute",
    "cleaning_validate",
    "descriptive",
    "inferential",
    "sensitivity",
    "chart_decisions",
    "charts",
    "report",
    "audit",
]

PROFILE_ONLY_STAGES = ["input", "route", "preflight", "profile", "report", "audit"]

_SKIP_DIRS = {
    ".git", ".hg", ".svn", ".codex-preview", "__pycache__",
    ".pytest_cache", ".ruff_cache", "outputs",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def input_fingerprint(path: Path, exclude: Optional[Path] = None) -> Dict[str, Any]:
    """Hash a file or a directory without hashing generated output directories."""
    path = path.resolve()
    exclude = exclude.resolve() if exclude else None
    if path.is_file():
        return {
            "kind": "file",
            "path": str(path),
            "sha256": _sha256_file(path),
            "bytes": path.stat().st_size,
            "files": 1,
        }
    if not path.is_dir():
        raise FileNotFoundError(str(path))

    files: List[Path] = []
    for current, dirs, names in os.walk(path):
        cur = Path(current)
        dirs[:] = sorted(
            d for d in dirs
            if d not in _SKIP_DIRS and not d.startswith(".")
            and (exclude is None or (cur / d).resolve() != exclude)
        )
        for name in sorted(names):
            candidate = (cur / name).resolve()
            if exclude and (candidate == exclude or exclude in candidate.parents):
                continue
            if name.startswith("."):
                continue
            files.append(candidate)

    h = hashlib.sha256()
    total = 0
    for candidate in sorted(files):
        rel = candidate.relative_to(path).as_posix()
        size = candidate.stat().st_size
        total += size
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(str(size).encode("ascii"))
        h.update(b"\0")
        h.update(_sha256_file(candidate).encode("ascii"))
        h.update(b"\n")
    return {
        "kind": "directory",
        "path": str(path),
        "sha256": h.hexdigest(),
        "bytes": total,
        "files": len(files),
    }


def paths_fingerprint(paths: Iterable[Path], label: str) -> Dict[str, Any]:
    """Fingerprint an explicit file list, for glob inputs."""
    resolved = sorted(path.resolve() for path in paths)
    h = hashlib.sha256()
    total = 0
    for path in resolved:
        size = path.stat().st_size
        total += size
        h.update(path.name.encode("utf-8"))
        h.update(b"\0")
        h.update(str(size).encode("ascii"))
        h.update(b"\0")
        h.update(_sha256_file(path).encode("ascii"))
        h.update(b"\n")
    return {
        "kind": "set",
        "path": label,
        "sha256": h.hexdigest(),
        "bytes": total,
        "files": len(resolved),
        "paths": [str(path) for path in resolved],
    }


def atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def load_state(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def new_state(
    input_meta: Dict[str, Any],
    outdir: Path,
    options: Dict[str, Any],
    stages: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    now = utc_now()
    return {
        "schema_version": STATE_SCHEMA,
        "status": "running",
        "started_at": now,
        "updated_at": now,
        "completed_at": None,
        "input": input_meta,
        "outdir": str(outdir.resolve()),
        "options": options,
        "stage_order": list(stages or STAGE_ORDER),
        "current_stage": None,
        "stages": {},
        "warnings": [],
    }


def record_stage(
    state: Dict[str, Any],
    stage: str,
    status: str,
    *,
    evidence: Optional[Iterable[str]] = None,
    command: Optional[List[str]] = None,
    message: Optional[str] = None,
    duration_ms: Optional[int] = None,
) -> Dict[str, Any]:
    now = utc_now()
    evidence = list(evidence or [])
    previous = (state.get("stages") or {}).get(stage) or {}
    entry = dict(previous)
    entry.update({
        "status": status,
        "updated_at": now,
        "evidence": list(evidence or []),
    })
    if status in ("completed", "skipped", "not_applicable"):
        paths = set(str(Path(p).resolve()) for p in (evidence or []))
        outdir = Path(state.get("outdir") or ".")
        # Include secondary deliverables: losing a PDF or figure must invalidate
        # its producing stage, even if its JSON manifest survived.
        patterns = {
            "cleaning_execute": ["cleaned/cleaned.csv", "cleaned/clean_*.py",
                                 "cleaned/cleaning_run.json", "cleaned/cleaning_report.md"],
            "charts": ["charts/*.png"],
            "timeseries": ["charts/fig_ts_overview.png"],
            "report": ["report.pdf", "report.html", "executive_summary.md"],
        }
        for pattern in patterns.get(stage, []):
            paths.update(str(p.resolve()) for p in outdir.glob(pattern) if p.is_file())
        if stage == "audit":
            paths.update(str(Path(p).with_suffix(".md").resolve()) for p in evidence
                         if Path(p).suffix == ".json" and Path(p).with_suffix(".md").is_file())
        entry["evidence"] = sorted(paths)
        entry["artifacts"] = [artifact_record(Path(p), outdir) for p in sorted(paths)]
        entry["producer_context"] = state.get("execution_context")
        order = state.get("stage_order") or STAGE_ORDER
        before = order[:order.index(stage)] if stage in order else order
        entry["upstream"] = {
            name: hashlib.sha256(json.dumps(
                (state.get("stages", {}).get(name) or {}).get("artifacts", []),
                sort_keys=True).encode("utf-8")).hexdigest()
            for name in before if name in state.get("stages", {})}
    if command is not None:
        entry["command"] = list(command)
    if message is not None:
        entry["message"] = message
    if duration_ms is not None:
        entry["duration_ms"] = duration_ms
    if status == "running" and "started_at" not in entry:
        entry["started_at"] = now
    if status in ("completed", "failed", "blocked", "skipped", "not_applicable"):
        entry["finished_at"] = now
    state.setdefault("stages", {})[stage] = entry
    state["current_stage"] = stage if status == "running" else None
    state["updated_at"] = now
    return state


def mark_run(
    state: Dict[str, Any],
    status: str,
    *,
    message: Optional[str] = None,
) -> Dict[str, Any]:
    state["status"] = status
    state["updated_at"] = utc_now()
    if status in ("completed", "failed", "blocked"):
        state["completed_at"] = state["updated_at"]
    if message:
        state.setdefault("warnings", []).append(message)
    return state


def stage_completed(state: Dict[str, Any], stage: str, evidence: Iterable[str]) -> bool:
    entry = (state.get("stages") or {}).get(stage) or {}
    if entry.get("status") != "completed":
        return False
    return (set(str(Path(p).resolve()) for p in evidence)
            <= set(entry.get("evidence") or [])
            and not stage_evidence_issues(state, stage))


def artifact_record(path: Path, outdir: Path) -> Dict[str, Any]:
    """Content fingerprint; directories exclude generated output trees."""
    return input_fingerprint(path, exclude=outdir)


def stage_evidence_issues(state: Dict[str, Any], stage: str) -> List[Dict[str, Any]]:
    entry = (state.get("stages") or {}).get(stage) or {}
    records = entry.get("artifacts")
    if records is None:
        return [{"stage": stage, "reason": "legacy evidence has no content hashes"}]
    issues = []
    outdir = Path(state.get("outdir") or ".")
    for recorded in records:
        path = Path(recorded["path"])
        try:
            current = artifact_record(path, outdir)
            if current.get("sha256") != recorded.get("sha256"):
                issues.append({"stage": stage, "path": str(path), "reason": "content changed"})
        except (OSError, ValueError) as exc:
            issues.append({"stage": stage, "path": str(path),
                           "reason": "missing or unreadable: %s" % exc})
    recorded_paths = {r["path"] for r in records}
    for path in entry.get("evidence") or []:
        if path not in recorded_paths:
            issues.append({"stage": stage, "path": path, "reason": "unsealed evidence"})
    for upstream, expected in (entry.get("upstream") or {}).items():
        artifacts = (state.get("stages", {}).get(upstream) or {}).get("artifacts", [])
        actual = hashlib.sha256(json.dumps(artifacts, sort_keys=True).encode("utf-8")).hexdigest()
        if actual != expected:
            issues.append({"stage": stage, "reason": "upstream evidence changed: %s" % upstream})
    return issues


def execution_context(root: Path, options: Dict[str, Any]) -> Dict[str, Any]:
    """Hash executable sources and method references, including dirty changes."""
    files = [root / "requirements.txt"]
    for folder in ("scripts", "references", "templates"):
        files.extend(p for p in (root / folder).rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts
                     and p.suffix in (".py", ".md", ".json", ".html", ".txt"))
    h = hashlib.sha256()
    for p in sorted(files):
        h.update(p.relative_to(root).as_posix().encode("utf-8"))
        h.update(_sha256_file(p).encode("ascii"))
    versions = {"python": platform.python_version()}
    for req in (root / "requirements.txt").read_text(encoding="utf-8").splitlines():
        name = re.split(r"[<>=~!;]", req.strip(), maxsplit=1)[0]
        if name and not name.startswith("#"):
            try:
                versions[name] = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:
                versions[name] = None
    return {"source_sha256": h.hexdigest(), "environment": versions,
            "options": {k: v for k, v in options.items()
                        if k not in ("answers", "force", "export_lockfile", "max_input_mb")}}


def validate_run(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    issues = []
    for stage, entry in (state.get("stages") or {}).items():
        if entry.get("status") in ("completed", "skipped", "not_applicable"):
            issues.extend(stage_evidence_issues(state, stage))
    return issues


def first_incomplete(state: Dict[str, Any]) -> Optional[str]:
    stages = state.get("stages") or {}
    for stage in state.get("stage_order") or STAGE_ORDER:
        if (stages.get(stage) or {}).get("status") != "completed":
            return stage
    return None


def stage_summary(state: Dict[str, Any]) -> Dict[str, Any]:
    stages = state.get("stages") or {}
    order = state.get("stage_order") or STAGE_ORDER
    return {
        "status": state.get("status"),
        "input": state.get("input", {}).get("path"),
        "outdir": state.get("outdir"),
        "completed": sum(
            1 for name in order
            if (stages.get(name) or {}).get("status") == "completed"
        ),
        "total": len(order),
        "next": first_incomplete(state),
        "audit_verdict": state.get("audit_verdict"),
        "stages": {
            name: (stages.get(name) or {}).get("status", "pending")
            for name in order
        },
    }


def _dirty_status_args(root: Path, exclude: Optional[Path]) -> List[str]:
    """`git status` arguments that leave everything under `exclude` out."""
    args = ["status", "--porcelain"]
    if exclude is None:
        return args
    try:
        relative = Path(exclude).resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return args                 # outside the repository: nothing to leave out
    if relative.parts:
        # literal: a directory named "data [1]" is a path, not a pattern
        args += ["--", ".", ":(exclude,literal)%s" % relative.as_posix()]
    return args


def pipeline_provenance(root: Path, exclude: Optional[Path] = None) -> Dict[str, Any]:
    """Identify the code that produced this run, not just the data.

    A report that says "re-run scripts/run_pipeline.py" is reproducible only
    against the exact code that ran. The README asks users to cite the commit;
    this records it so the citation does not depend on the user remembering.

    `exclude` is the run's own output directory. Its files are left out of the
    dirty check wherever in the run this is called: a run that writes inside
    the repository makes `git status` non-empty by itself, and a report or
    lockfile written at the end of such a run would otherwise describe clean
    code as "dirty" and tell readers the commit does not reproduce it.
    """
    root = Path(root)
    try:
        def _git(*args: str) -> str:
            proc = subprocess.run(
                ["git", "-C", str(root), *args],
                capture_output=True, text=True, timeout=15,
            )
            if proc.returncode != 0:
                raise RuntimeError(proc.stderr.strip() or "git exited %d" % proc.returncode)
            return proc.stdout.strip()

        # An installed wheel may sit in a venv inside some unrelated checkout.
        # That parent repository's commit does not identify the installed code.
        if Path(_git("rev-parse", "--show-toplevel")).resolve() != root.resolve():
            raise RuntimeError("runtime is not the repository root")
        commit = _git("rev-parse", "HEAD")
        status = _git(*_dirty_status_args(root, exclude))
        branch = _git("rev-parse", "--abbrev-ref", "HEAD")
        describe = ""
        try:
            describe = _git("describe", "--tags", "--always", "--dirty")
        except Exception:
            pass
        if describe.endswith("-dirty") and not status:
            # describe cannot leave a directory out, so what it saw was the
            # run's own output; the filtered status is the claim about code.
            describe = describe[: -len("-dirty")]
        return {
            "git_commit": commit,
            "git_branch": branch,
            "git_dirty": bool(status),
            "git_dirty_files": status.count("\n") + (1 if status else 0),
            "git_describe": describe or None,
            "note": ("working tree was dirty when this run started; the commit "
                     "alone does not reproduce it" if status else
                     "commit is sufficient to reproduce the pipeline code"),
        }
    except Exception as exc:
        try:
            package_version = importlib.metadata.version("data-master")
        except importlib.metadata.PackageNotFoundError:
            package_version = None
        return {
            "git_commit": None,
            "git_dirty": None,
            "package_version": package_version,
            "note": "git unavailable or not a repository (%s); cite the code "
                    "version manually" % type(exc).__name__,
        }


def invalidate_stages_from(state: Dict[str, Any], first_stage: str,
                           reason: str) -> List[str]:
    """Drop completed stage records from `first_stage` onward so they re-run.

    Used when an input to a mid-pipeline stage changes without the pipeline
    input itself changing -- today, a user answers file whose contents differ
    from the one the recorded stages were built from. Stages before
    `first_stage` keep their evidence; everything after it is stale because it
    reads the cleaned data the changed plan produces.
    """
    order = state.get("stage_order") or STAGE_ORDER
    if first_stage not in order:
        return []
    stale = [s for s in order[order.index(first_stage):]]
    stages = state.setdefault("stages", {})
    # Environment exports are attached after the ordinary stage order.
    stages.pop("lockfile", None)
    for name in stale:
        stages.pop(name, None)
    state.setdefault("warnings", []).append(
        "%s invalidated (%s); they will re-run" % (", ".join(stale), reason))
    return stale
