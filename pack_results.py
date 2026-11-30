#!/usr/bin/env python3
"""Pack one run's candidate reports into result.jsonl for private judging."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

from codit_bench import evaluation_runtime as runtime


def pack_results(cases_dir: Path, run_dir: Path, output: Path) -> int:
    """Pack existing reports from exactly one relative run directory."""
    if (
        run_dir.is_absolute() or not run_dir.parts or ".." in run_dir.parts
        or run_dir.parts[0] in {"input", "oracle", "collect"}
    ):
        raise ValueError("run directory must be a relative evaluation output directory")
    cases_dir = cases_dir.expanduser().resolve()
    records = []
    identities = set()
    sources = set()
    for case in runtime.discover_case_dirs(cases_dir):
        for input_path in runtime.find_input_files(case):
            name = runtime.case_name(input_path)
            candidate = case / run_dir / f"{name}_output.json"
            if not candidate.is_file():
                continue
            if not candidate.resolve().is_relative_to(case.resolve()):
                raise ValueError(f"candidate escapes case directory: {candidate}")
            data = json.loads(input_path.read_text(encoding="utf-8"))
            repo_url = data.get("repo") if isinstance(data, dict) else None
            match = re.fullmatch(
                r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)", repo_url,
            ) if isinstance(repo_url, str) else None
            if match is None or match[2] in {".", ".."}:
                raise ValueError(f"{input_path}: expected a GitHub repository URL")
            issue = data.get("bug_issue")
            if type(issue) is not int or issue < 1:
                raise ValueError(f"{input_path}: bug_issue must be a positive integer")
            repo = f"{match[1]}/{match[2]}"
            if name != f"{match[1]}_{match[2]}_{issue}":
                raise ValueError(f"{input_path}: case name does not match repo and bug_issue")
            identity = (repo, issue)
            if identity in identities:
                raise ValueError(f"duplicate case in run: {repo}#{issue}")
            identities.add(identity)
            result = runtime.normalize_candidate(json.loads(candidate.read_text(encoding="utf-8")))
            records.append({"repo": repo, "bug_issue": issue, "result": result})
            sources.update((input_path.resolve(), candidate.resolve()))
    if not records:
        raise ValueError(f"no candidate reports found under {cases_dir} for run {run_dir}")
    if output.resolve() in sources:
        raise ValueError("bundle output must not overwrite a source input or candidate")
    records.sort(key=lambda record: (record["repo"], record["bug_issue"]))
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        temporary_path.replace(output)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return len(records)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases_dir", type=Path)
    parser.add_argument(
        "--output-dir", type=runtime.output_dir_name, required=True,
        help="run directory relative to each case",
    )
    parser.add_argument("--output", type=Path, default=Path("result.jsonl"))
    options = parser.parse_args(argv)
    try:
        count = pack_results(options.cases_dir, options.output_dir, options.output)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"Packed {count} candidate reports into {options.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
