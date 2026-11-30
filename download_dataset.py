#!/usr/bin/env python3
"""Download Codit-Bench inputs from Hugging Face into a local case directory."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from codit_bench.dataset import download_dataset


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases_dir", type=Path)
    parser.add_argument(
        "--dataset", default="FM-Agent/Codit-Bench",
        help="Hugging Face dataset repo ID (default: %(default)s)",
    )
    parser.add_argument("--filename", default="data/test.jsonl")
    parser.add_argument("--revision")
    options = parser.parse_args(argv)
    try:
        count = download_dataset(
            options.dataset, options.cases_dir.expanduser().resolve(),
            filename=options.filename, revision=options.revision,
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"Downloaded {count} case inputs to {options.cases_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
