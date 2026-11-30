"""Independent filesystem, repository and report helpers for evaluation agents."""

from __future__ import annotations

import argparse
import fcntl
import json
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


RESULT_FILE = "core_result.json"
def log(message: str) -> None:
    """Print a progress line to stderr so stdout stays clean for results."""
    print(message, file=sys.stderr, flush=True)


def run_cmd(cmd: list[str], *, cwd: Path | None = None, timeout: int | None = None) -> subprocess.CompletedProcess:
    """Run a command, returning the CompletedProcess (output captured as text)."""
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


@contextmanager
def file_lock(lock_path: Path) -> Iterator[None]:
    """Hold an exclusive advisory lock on lock_path for the context duration."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def check_environment() -> None:
    """Fail early when required tools are missing.

    The bug-finding prompt tells the agent to search the repository with rg
    (ripgrep), so it must be on PATH before any case runs.
    """
    if shutil.which("rg") is None:
        raise RuntimeError(
            "rg (ripgrep) is not available on PATH; the bug-finding prompt relies "
            "on it for code search. Install it (e.g. `brew install ripgrep`) and retry."
        )


def output_dir_name(value: str) -> Path:
    """Parse --output-dir as a safe path relative to each case directory."""
    path = Path(value)
    parts = value.split("/")
    if (
        not value
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in parts)
        or "\\" in value
    ):
        raise argparse.ArgumentTypeError(
            "--output-dir must be a relative path without '.' or '..' components, "
            "such as 'mini-model/run1'; absolute paths are not supported"
        )
    return path


def find_input_files(task_dir: Path) -> list[Path]:
    """Find case inputs under <task_dir>/input/*_input.json."""
    return sorted(path for path in (task_dir / "input").glob("*_input.json") if path.is_file())


def case_name(input_path: Path) -> str:
    """Derive the case name from the input file name.

    django_django_26552_input.json -> django_django_26552
    """
    return input_path.stem.removesuffix("_input")


def discover_case_dirs(base_dir: Path) -> list[Path]:
    """Find benchmark case directories under an <owner_repo> or <benchmark> directory.

    Returns the directory itself if it already contains input files;
    otherwise its immediate subdirectories that do; otherwise recurses one
    level deeper (a <benchmark> directory holds <owner_repo> directories,
    each of which holds the case directories).
    """
    if find_input_files(base_dir):
        return [base_dir]
    direct = sorted(
        subdir
        for subdir in base_dir.iterdir()
        if subdir.is_dir() and find_input_files(subdir)
    )
    if direct:
        return direct
    cases: list[Path] = []
    for subdir in sorted(d for d in base_dir.iterdir() if d.is_dir()):
        cases.extend(discover_case_dirs(subdir))
    return cases


def repo_dir_name(repo_url: str) -> str:
    """Derive the store directory name from the repository URL.

    https://github.com/django/django -> django_django
    """
    cleaned = repo_url.strip().rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[: -len(".git")]
    parts = [p for p in cleaned.split("/") if p and not p.endswith(":")]
    if len(parts) >= 2:
        return "_".join(parts[-2:])
    return parts[-1] if parts else "repo"


def store_lock_path(repos_dir: Path, repo_name: str) -> Path:
    return repos_dir / ".locks" / f"{repo_name}.lock"


def ensure_store(repo_url: str, commit: str, repos_dir: Path) -> Path:
    """Clone (once) and make sure the commit is available in the bare store.

    All operations are serialized by the per-repository store lock, so any
    number of cases can share the store concurrently.
    """
    repos_dir.mkdir(parents=True, exist_ok=True)
    repo_name = repo_dir_name(repo_url)
    store_dir = repos_dir / f"{repo_name}.git"

    with file_lock(store_lock_path(repos_dir, repo_name)):
        if not store_dir.exists():
            log(f"Cloning {repo_url} -> {store_dir}")
            result = run_cmd(
                ["git", "clone", "--bare", "--filter=blob:none", repo_url, str(store_dir)],
                timeout=600,
            )
            if result.returncode != 0:
                log("Blobless clone failed, retrying with a plain clone...")
                result = run_cmd(
                    ["git", "clone", "--bare", repo_url, str(store_dir)],
                    timeout=600,
                )
                if result.returncode != 0:
                    raise RuntimeError(f"git clone failed: {result.stderr.strip()}")

        available = run_cmd(
            ["git", "-C", str(store_dir), "cat-file", "-e", f"{commit}^{{commit}}"]
        )
        if available.returncode != 0:
            log(f"Fetching {commit} into {store_dir}")
            fetch = run_cmd(
                ["git", "-C", str(store_dir), "fetch", "--filter=blob:none", "origin", commit]
            )
            if fetch.returncode != 0:
                fetch = run_cmd(["git", "-C", str(store_dir), "fetch", "origin"])
                if fetch.returncode != 0:
                    raise RuntimeError(f"git fetch failed: {fetch.stderr.strip()}")
            available = run_cmd(
                ["git", "-C", str(store_dir), "cat-file", "-e", f"{commit}^{{commit}}"]
            )
            if available.returncode != 0:
                raise RuntimeError(
                    f"commit {commit} not found in {repo_url} after fetch"
                )
    return store_dir


def export_snapshot(store: Path, commit: str, destination: Path) -> None:
    """Export the buggy source tree without repository metadata."""
    with tempfile.TemporaryFile() as archive:
        result = subprocess.run(
            ["git", "-C", str(store), "archive", "--format=tar", commit],
            stdout=archive, stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise RuntimeError(
                f"git archive failed: {result.stderr.decode(errors='replace').strip()}"
            )
        archive.seek(0)
        result = subprocess.run(
            ["tar", "-xf", "-", "-C", str(destination)],
            stdin=archive, stderr=subprocess.PIPE,
        )
        if result.returncode:
            raise RuntimeError(
                f"snapshot extraction failed: {result.stderr.decode(errors='replace').strip()}"
            )


def model_token(model: str) -> str:
    """Filesystem-safe token for a model name in worktree and lock paths."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


def normalize_candidate(result: Any) -> dict[str, Any]:
    """Normalize the agent report to the benchmark candidate format."""
    if not isinstance(result, dict):
        raise RuntimeError("agent report must be a JSON object")
    if set(result) != {"bugs"} or not isinstance(result["bugs"], list):
        raise RuntimeError("agent report must contain only a bugs array")
    bugs = []
    for index, bug in enumerate(result["bugs"]):
        label = f"bugs[{index}]"
        if not isinstance(bug, dict) or set(bug) != {"bug_func", "bug_desc"}:
            raise RuntimeError(f"{label} must contain exactly bug_func and bug_desc")
        functions = bug["bug_func"]
        if (not isinstance(functions, list) or not functions
                or any(not isinstance(f, str) or not f.strip() for f in functions)):
            raise RuntimeError(f"{label}.bug_func must be a non-empty array of strings")
        description = bug["bug_desc"]
        if not isinstance(description, str) or not description.strip():
            raise RuntimeError(f"{label}.bug_desc must be a non-empty string")
        bugs.append({
            "bug_func": list(dict.fromkeys(f.strip() for f in functions)),
            "bug_desc": description.strip(),
        })
    return {"bugs": bugs}


def read_candidate(workspace: Path, *, empty_if_missing: bool = False) -> dict[str, Any]:
    """Read only the agent-written report, never examples printed to stdout."""
    report = workspace / RESULT_FILE
    if not report.is_file():
        if empty_if_missing:
            return {"bugs": []}
        raise RuntimeError(f"agent did not write {RESULT_FILE}")
    return normalize_candidate(json.loads(report.read_text(encoding="utf-8")))
