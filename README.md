# BR-bench: Benchmarking Large Language Models for Bug Finding

**Can LLMs find bugs through static analysis without a bug report?**

BR-bench (BugReason-Bench) evaluates static bug finding in real software projects.
Each task provides a buggy codebase, a function-level call graph defining the
analysis scope, and a specification of the expected behavior. The model inspects
the source code and reports faulty functions with an explanation of the bug's
trigger conditions and root cause.

**517 tasks · 39 repositories · 8 programming languages**

[Dataset on Hugging Face](https://huggingface.co/datasets/FM-Agent/BR-bench)

This repository runs the benchmark with [mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent)
and packages predictions for scoring against hidden ground truth.

## Dataset

The tasks come from real bugs in projects such as Django, DuckDB, SymPy,
Matplotlib, Kubernetes, and Redis. They cover Python, Go, C++, C, TypeScript,
Java, Rust, and JavaScript, with bugs involving logic, interfaces, resources,
checks, concurrency, performance, support, and security.

Every task asks the model to identify directly faulty functions within the supplied
call graph and explain why the code violates the specification. The model may
read surrounding source for context. Analysis is static and read-only: running
code or tests, modifying source, accessing the network, and consulting bug reports,
fixes, or Git history are prohibited by the evaluation protocol.

The public dataset contains six fields:

| Field | Content |
| --- | --- |
| `repo` | GitHub repository in `owner/repo` format |
| `buggy_commit` | Commit containing the bug |
| `bug_issue` | Source issue or report number |
| `solve_pr` | Fixing pull request number |
| `call_graph` | Function nodes and their call relationships |
| `graph_spec` | Expected behavior of the scoped code |

The model's task prompt contains `call_graph` and `graph_spec`, alongside access
to the buggy source code. Issue and PR numbers are provenance metadata and are
not included in the task prompt. Ground-truth bug descriptions and faulty-function
labels are withheld for scoring.

## Run the benchmark

Requires **Python 3.11+, [uv](https://docs.astral.sh/uv/), Git, bash, tar, and
ripgrep (`rg`)** on Linux or macOS. Run the following from the repository root.

### 1. Install

```bash
git submodule update --init --recursive
uv sync --locked
```

### 2. Download the dataset

```bash
uv run python download_dataset.py cases
```

This downloads the 517 tasks from `FM-Agent/BR-bench` into `cases/`.
To use a specific dataset version, add `--revision COMMIT_OR_TAG`.
When switching dataset versions, use a new cases directory to keep each run's
inputs and results together. Downloads reject conflicting inputs or local cases
absent from the selected dataset.

### 3. Configure your model

Edit [bugfind.yaml](bugfind.yaml): set `model.model_name` and the provider, API
base URL, and API key under `model.model_kwargs`. Keep the supplied task prompts
and **50-step budget** unchanged for comparable runs.

### 4. Run evaluation

```bash
uv run python evaluation.py cases --workers 4 --output-dir run1
```

This runs up to four tasks concurrently and saves each task's report, log, and
trajectory under `cases/<owner_repo>/<issue>/run1/`.
Existing reports are skipped, so the same command can resume an interrupted run.

To try a single task first:

```bash
uv run python evaluation.py cases/django_django/31500 --output-dir run1
```

Use `--workers 1` for a sequential full run, `--model MODEL` to override the model
name, or `--force` to rerun completed tasks. Use a different `--output-dir` for
each model or repeated run. All options are listed by `evaluation.py --help`.

## Submit predictions

Package one run into a single submission file:

```bash
uv run python pack_results.py cases --output-dir run1 --output result.jsonl
```

Submit `result.jsonl` for scoring. It contains each case's identifier and predicted
bug list; logs and trajectories are not included. The script prints how many
reports it packed. Missing reports are omitted, so check that it includes all
**517 tasks** for a full benchmark run.

A task passes when at least one prediction identifies the target bug's directly
faulty functions and correctly explains its root cause. Pass rate is the fraction
of tasks that pass. Official scoring uses hidden ground truth and is performed
separately; the commands in this repository generate and package predictions.
