# CA-Bench — Can Large Language Models Find Bugs in Code Auditing?

The Code Audit Benchmark (CA-Bench) evaluates whether LLMs can find unknown bugs
in real software projects through static code auditing. Each task provides a buggy
code snapshot, a bounded function-level call graph, and a behavioral specification
that describes expected behavior and supplies relevant domain knowledge.

**516 tasks · 39 repositories**

The paper evaluates 11 models on all 516 tasks. Pass rates range from 12.02%
to 48.06%.

This repository runs the benchmark with a modified mini-swe-agent and packages
predictions for scoring against hidden ground truth. The public dataset is hosted
under the `FM-Agent/CA-Bench` identifier.
[Dataset on Hugging Face](https://huggingface.co/datasets/FM-Agent/CA-Bench) ·
[mini-swe-agent upstream](https://github.com/SWE-agent/mini-swe-agent)

## Dataset

The dataset includes 307 tasks from SWE-bench Verified, 82 from SWE-Bench Pro,
and 127 from recent issues in other popular repositories. Projects include
Django, DuckDB, SymPy, Matplotlib, Kubernetes, and Redis. Languages include
Python, Go, C++, C, TypeScript, Java, and Rust.

An automated pipeline analyzes resolved GitHub issues and linked pull requests,
builds bounded call graphs, generates behavioral specifications, and grades each
bug for difficulty and criticality. Each task is assigned one of eight categories
covering logic, interfaces, resources, checks, concurrency, performance, support,
and security.

The public dataset contains six fields.

| Field | Content |
| --- | --- |
| `repo` | GitHub repository in `owner/repo` format |
| `buggy_commit` | Commit containing the bug |
| `bug_issue` | Source issue or report number |
| `solve_pr` | Fixing pull request number |
| `call_graph` | Function nodes and caller-to-callee edges with callsites |
| `graph_spec` | Expected behavior of the scoped code and relevant domain knowledge |

The runner gives the model the buggy source snapshot, `call_graph`, and
`graph_spec`. Issue and PR numbers serve as provenance metadata. Hidden ground
truth records the directly faulty functions, trigger conditions, faulty operation,
and root cause for scoring.

## Audit protocol

All models use the same prompts, tools, output format, and 50-step budget. The
model reads every function in the call graph and may inspect surrounding code
for context. The protocol permits read-only file inspection and code search, and
prohibits executing code or tests, modifying source, accessing the network or Git
history, and consulting the target issue or fix.

Each prediction lists the directly faulty functions (`bug_func`) within the
supplied graph and describes the trigger conditions, faulty operation, and root
cause (`bug_desc`). The report may contain multiple predictions. An empty `bugs`
list records a no-report outcome. [Report schema](schemas/candidate-result.schema.json)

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

This downloads the 516 tasks from `FM-Agent/CA-Bench` into `cases/`.
To use a specific dataset version, add `--revision COMMIT_OR_TAG`.
When switching dataset versions, use a new cases directory to keep each run's
inputs and results together. Downloads reject conflicting inputs or local cases
absent from the selected dataset.

### 3. Configure your model

Set `model.model_name` and configure the provider, API base URL, and API key under
`model.model_kwargs`. Use the supplied prompts and 50-step budget for comparable
runs. [Model configuration](bugfind.yaml)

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

Package one run into a single submission file.

```bash
uv run python pack_results.py cases --output-dir run1 --output result.jsonl
```

Submit `result.jsonl` for scoring. Each row contains `repo`, `bug_issue`, and
`result`. The script prints the number of reports it packed. Check for 516 reports
for a full run, including any reports with an empty `bugs` list.

## Scoring

Under the paper's protocol, a task passes when at least one prediction satisfies both
checks against the hidden ground truth.

- **Function match.** The predicted set of directly faulty functions exactly
  matches the ground-truth set.
- **Semantic match.** At least two of three independent LLM judges agree that
  the same prediction matches the trigger conditions, faulty operation, and root
  cause.

A nonempty list with zero passing predictions is a mismatch. An empty prediction
list is a no-report. **Pass rate** is the number of passing tasks divided by the
number of evaluated tasks. **Precision** is the number of passing tasks divided
by the total number of reported bugs. Scoring is performed separately using
hidden ground truth.
