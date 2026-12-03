# Codit-Bench — Can Large Language Models Find Bugs in Code Auditing?

[Paper](https://arxiv.org/abs/2612.01110) · [Codit-Bench Website](https://fm-agent.ai/codit_bench) · [Dataset on Hugging Face](https://huggingface.co/datasets/FM-Agent/Codit-Bench)

The Code Audit Benchmark (Codit-Bench) contains **516 tasks** that evaluate whether
LLMs can find unknown bugs through static code auditing.

## Task and evaluation

<img align="right" width="32%" src="assets/task-example.png" alt="Task example from Fig. 1 showing the code snapshot, scoped call graph, behavioral specification, and hidden ground truth.">

Each task provides a buggy code snapshot, a bounded function-level call graph,
and a behavioral specification that describes expected behavior and supplies
relevant domain knowledge. Each task targets one bug, and its ground truth is
held out for scoring.

This repository runs the benchmark with a modified mini-swe-agent and packages
predictions for scoring.

All models use the same prompts, tools, output format, and 50-step budget. The
model reads every function in the call graph and may inspect surrounding code
for context. The protocol permits read-only file inspection and code search, and
prohibits executing code or tests, modifying source, accessing the network or Git
history, and consulting the target issue or fix.

### Model output

The model returns zero or more bug predictions. For each bug, it identifies the
directly faulty functions in the supplied call graph and explains the trigger
conditions, the faulty operation, and the root cause.

### Scoring

A task passes if at least one prediction meets both conditions against the
hidden ground truth.

- **Function match.** The predicted set exactly matches the set of directly faulty
  functions.
- **Semantic match.** The explanation matches the trigger conditions, faulty
  operation, and root cause in meaning.

<br clear="all">

## Run the benchmark

Requires **Python 3.11+, uv, Git, bash, tar, and
ripgrep (`rg`)** on Linux or macOS.

### 1. Install

```bash
git clone --recurse-submodules https://github.com/fmagent-project/Codit-Bench.git
cd Codit-Bench
uv sync --locked
```

### 2. Download the dataset

```bash
uv run python download_dataset.py cases
```

This downloads the 516 tasks from `FM-Agent/Codit-Bench` into `cases/`.
Downloads reject conflicting inputs or local cases absent from the dataset.

### 3. Configure your model

Set `model.model_name` and configure the provider, API base URL, and API key under
`model.model_kwargs`. Use the supplied prompts and 50-step budget for comparable
runs. The model configuration is in `bugfind.yaml`.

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
for a full run, including tasks for which the model reported no bugs.

## Citation

```bibtex
@misc{feng2026coditbenchlargelanguage,
      title={Codit-Bench - Can Large Language Models Find Bugs in Code Auditing?},
      author={Yuesong Feng and Zheng Zhang and Haoran Ding and Zhaoguo Wang},
      year={2026},
      eprint={2612.01110},
      archivePrefix={arXiv},
      primaryClass={cs.SE},
      url={https://arxiv.org/abs/2612.01110},
}
```
