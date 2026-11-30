#!/usr/bin/env python3
"""Run Codit-Bench on local case inputs using mini-swe-agent."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values

from codit_bench import runner


ROOT = Path(__file__).resolve().parent


def ensure_mini_submodule() -> Path:
    """Initialize the registered upstream submodule when its CLI is absent."""
    mini_root = ROOT / "mini-swe-agent"
    script = mini_root / "src/minisweagent/run/mini.py"
    if script.is_file():
        return mini_root
    if not (ROOT / ".git").exists():
        raise RuntimeError(
            "mini-swe-agent submodule is not initialized; "
            "clone Codit-Bench with --recurse-submodules"
        )
    completed = subprocess.run(
        ["git", "submodule", "update", "--init", "--recursive", "mini-swe-agent"],
        cwd=ROOT, text=True,
    )
    if completed.returncode or not script.is_file():
        raise RuntimeError(
            "failed to initialize mini-swe-agent submodule; "
            "run git submodule update --init --recursive mini-swe-agent"
        )
    return mini_root


def load_environment() -> dict[str, str]:
    """Load this project's dotenv settings with process environment taking priority."""
    environment = {
        key: value for key, value in dotenv_values(ROOT / ".env").items()
        if value is not None
    }
    environment.update(os.environ)
    return environment


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "bugfind.yaml")
    options = runner.parse_arguments(sys.argv[1:] if argv is None else argv, parser=parser)
    try:
        mini_root = ensure_mini_submodule()
        model = runner.resolve_model(options.model, options.config)
        return runner.run(
            options, model=model, config_path=options.config,
            mini_root=mini_root, environment=load_environment(),
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
