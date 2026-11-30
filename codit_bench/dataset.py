"""Download flat Hugging Face JSONL records and materialize evaluation inputs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
from huggingface_hub import hf_hub_download
from huggingface_hub.errors import HfHubHTTPError, HFValidationError


INPUT_FIELDS = ("repo", "buggy_commit", "bug_issue", "solve_pr", "call_graph", "graph_spec")


def input_destination(record: Any, cases_dir: Path) -> tuple[Path, dict[str, Any]]:
    """Validate dataset-controlled paths before writing an input record."""
    if not isinstance(record, dict):
        raise ValueError("dataset row must be a JSON object")
    missing = [field for field in INPUT_FIELDS if field not in record]
    if missing:
        raise ValueError(f"dataset row missing input fields: {', '.join(missing)}")
    unexpected = set(record).difference(INPUT_FIELDS)
    if unexpected:
        raise ValueError(f"dataset row contains unexpected input fields: {sorted(unexpected)}")
    repo = record["repo"]
    if not isinstance(repo, str) or not re.fullmatch(
        r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo,
    ):
        raise ValueError("dataset repo must use owner/repo format")
    repo_parts = repo.split("/")
    if any(part in {".", ".."} for part in repo_parts):
        raise ValueError("dataset repo contains an unsafe path component")
    for field in ("bug_issue", "solve_pr"):
        if type(record[field]) is not int or record[field] < 1:
            raise ValueError(f"dataset {field} must be a positive integer")
    if not isinstance(record["buggy_commit"], str) or not re.fullmatch(
        r"[0-9a-fA-F]{7,64}", record["buggy_commit"],
    ):
        raise ValueError("dataset buggy_commit must be a commit hash")
    if not isinstance(record["call_graph"], dict):
        raise ValueError("dataset call_graph must be an object")
    repo_name = "_".join(repo_parts)
    issue_number = str(record["bug_issue"])
    name = f"{repo_name}_{issue_number}"
    path = cases_dir / repo_name / issue_number / "input" / f"{name}_input.json"
    return path, {**record, "repo": f"https://github.com/{repo}"}


def materialize_dataset(source: Path, cases_dir: Path) -> int:
    """Write only inputs, rejecting duplicate cases and conflicting existing data."""
    records: dict[Path, dict[str, Any]] = {}
    with source.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                path, inputs = input_destination(json.loads(line), cases_dir)
            except ValueError as error:
                raise ValueError(f"{source}:{line_number}: {error}") from error
            if path in records:
                raise ValueError(f"{source}:{line_number}: duplicate case: {path}")
            records[path] = inputs
    if not records:
        raise ValueError(f"no dataset records found in {source}")
    extra_inputs = sorted(set(cases_dir.glob("*/*/input/*_input.json")) - records.keys())
    if extra_inputs:
        raise ValueError(
            f"existing case is absent from dataset: {extra_inputs[0]}; use a new cases directory"
        )
    for path, inputs in records.items():
        if not path.resolve().is_relative_to(cases_dir.resolve()):
            raise ValueError(f"input path escapes cases directory: {path}")
        if path.exists() and json.loads(path.read_text(encoding="utf-8")) != inputs:
            raise ValueError(f"existing input has different data: {path}; use a new cases directory")
    for path, inputs in records.items():
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(inputs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(records)


def download_dataset(
    repo_id: str, cases_dir: Path, *, filename: str = "data/test.jsonl",
    revision: str | None = None,
) -> int:
    """Download one input-only dataset JSONL file."""
    try:
        source = hf_hub_download(
            repo_id=repo_id, repo_type="dataset", filename=filename, revision=revision,
        )
    except (httpx.HTTPError, HfHubHTTPError, HFValidationError) as error:
        raise RuntimeError(f"cannot download {repo_id}/{filename}: {error}") from error
    return materialize_dataset(Path(source), cases_dir)
