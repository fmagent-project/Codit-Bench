"""Run mini-swe-agent on isolated benchmark source snapshots."""

from __future__ import annotations

import argparse
import json
import os
import pty
import shlex
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

from . import evaluation_runtime as runtime


def parse_arguments(
    arguments: list[str], *, parser: argparse.ArgumentParser | None = None,
) -> argparse.Namespace:
    """Parse the case options shared with the original evaluation agent."""
    if parser is None:
        parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("--repos-dir", type=Path, default=Path.cwd() / ".repos")
    parser.add_argument("--model")
    parser.add_argument("--output-dir", type=runtime.output_dir_name)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workers", type=int, nargs="?", const=4)
    options = parser.parse_args(arguments)
    if options.workers is not None and options.workers < 1:
        parser.error("--workers must be at least 1")
    return options


def resolve_model(
    override: str | None, config_path: Path,
) -> str:
    """Resolve the model using the same priority as mini's CLI."""
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError(f"expected a configuration object in {config_path}")
    model_config = config.get("model")
    if model_config is not None and not isinstance(model_config, dict):
        raise ValueError(f"expected a model object in {config_path}")
    model = (
        override
        or (model_config or {}).get("model_name")
    )
    if not isinstance(model, str) or not model.strip():
        raise ValueError("set model.model_name in bugfind.yaml or pass --model")
    return model.strip()


def output_model_name(model: str) -> str:
    """Return the filesystem-safe model label without its provider prefix."""
    return runtime.model_token(model.rsplit("/", 1)[-1])


def build_task(input_data: dict[str, Any]) -> str:
    """Provide case context for the config's bug-finding instance template."""
    call_graph = input_data.get("call_graph")
    if not isinstance(call_graph, dict):
        raise ValueError("input must contain a call_graph object")
    task = "Call graph:\n" + json.dumps(call_graph, indent=2, ensure_ascii=False)
    graph_spec = input_data.get("graph_spec")
    if graph_spec:
        task += "\n\nCall graph specification:\n" + (
            graph_spec if isinstance(graph_spec, str)
            else json.dumps(graph_spec, indent=2, ensure_ascii=False)
        )
    return task


def run_mini_streaming(
    command: list[str], *, cwd: Path, case_log_path: Path, header: str,
    env: dict[str, str],
) -> int:
    """Run mini with terminal input and log both output streams."""
    master, slave = pty.openpty()
    try:
        with case_log_path.open("w", encoding="utf-8") as log_file:
            log_file.write(header)
            log_file.flush()
            process = subprocess.Popen(
                command, cwd=cwd, stdin=slave, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                env=env,
            )
            os.close(slave)
            slave = -1
            lock = threading.Lock()

            def consume(stream: Any, is_stderr: bool) -> None:
                first = True
                with stream:
                    for line in stream:
                        with lock:
                            if is_stderr and first:
                                log_file.write("\n--- stderr ---\n")
                            log_file.write(line)
                            log_file.flush()
                        first = False

            threads = [
                threading.Thread(target=consume, args=(process.stdout, False)),
                threading.Thread(target=consume, args=(process.stderr, True)),
            ]
            for thread in threads:
                thread.start()
            try:
                exit_code = process.wait()
            except KeyboardInterrupt:
                process.terminate()
                process.wait()
                raise
            finally:
                for thread in threads:
                    thread.join()
            return exit_code
    finally:
        os.close(master)
        if slave != -1:
            os.close(slave)


def process_input(
    input_path: Path,
    *,
    options: argparse.Namespace,
    model: str,
    config_path: Path,
    mini_root: Path,
    environment: dict[str, str],
) -> int:
    """Run one isolated case, preserve logs, and normalize the bug report."""
    name = runtime.case_name(input_path)
    prefix = "mini"
    isolation = f"{prefix}-{output_model_name(model)}"
    repos_dir = options.repos_dir.expanduser().resolve()
    task_dir = input_path.parent.parent
    output_dir = task_dir / (options.output_dir or isolation)
    output_path = output_dir / f"{name}_output.json"
    console_log = output_dir / f"{name}_agent.log"
    trajectory_path = output_dir / f"{name}_trajectory.json"
    temporary_workspace = None
    with runtime.file_lock(repos_dir / ".locks" / f"{name}.{runtime.model_token(isolation)}.lock"):
        if output_path.exists() and not options.force:
            runtime.log(f"Skipping {name}: {output_path} already exists (use --force to rerun)")
            return 0
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path.unlink(missing_ok=True)
        trajectory_path.unlink(missing_ok=True)
        try:
            data = json.loads(input_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"{input_path}: expected a JSON object")
            for key in ("repo", "buggy_commit"):
                if not isinstance(data.get(key), str) or not data[key].strip():
                    raise ValueError(f"{input_path}: missing {key}")
            task = build_task(data)
            store = runtime.ensure_store(data["repo"], data["buggy_commit"], repos_dir)
            temporary_workspace = tempfile.TemporaryDirectory(prefix=f"{prefix}-", dir=repos_dir)
            worktree = Path(temporary_workspace.name)
            runtime.export_snapshot(store, data["buggy_commit"], worktree)
            (worktree / runtime.RESULT_FILE).unlink(missing_ok=True)
            command = [
                sys.executable, "-m", "minisweagent.run.mini",
                "-c", str(config_path.resolve()),
                "-c", f"environment.cwd={worktree}", "-y", "--exit-immediately",
                "-o", str(trajectory_path), "--model", model, "-t", task,
            ]
            header = (
                f"mini-swe-agent run for {name}\nworkspace: {worktree}\n"
                f"model: {model}\nconfig: {config_path}\n"
                f"trajectory: {trajectory_path}\n\n--- command ---\n{shlex.join(command)}\n"
                "\n--- mini-swe-agent output ---\n"
            )
            mini_environment = {**environment, "PYTHONUNBUFFERED": "1", "MSWEA_CONFIGURED": "true"}
            mini_environment.pop("VIRTUAL_ENV", None)
            source_path = str((mini_root / "src").resolve())
            existing_pythonpath = mini_environment.get("PYTHONPATH", "")
            mini_environment["PYTHONPATH"] = os.pathsep.join(
                part for part in (source_path, existing_pythonpath) if part
            )
            exit_code = run_mini_streaming(
                command, cwd=mini_root, case_log_path=console_log, header=header,
                env=mini_environment,
            )
            exit_status = None
            if trajectory_path.is_file():
                trajectory = json.loads(trajectory_path.read_text(encoding="utf-8"))
                exit_status = trajectory.get("info", {}).get("exit_status")
            result = runtime.read_candidate(
                worktree, empty_if_missing=exit_status == "LimitsExceeded",
            )
            if exit_status == "LimitsExceeded" and not (worktree / runtime.RESULT_FILE).is_file():
                with console_log.open("a", encoding="utf-8") as log_file:
                    log_file.write(
                        '\n--- result ---\nLimitsExceeded: no report file; wrote {"bugs": []}\n'
                    )
            output_path.write_text(
                json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
            )
            runtime.log(f"  result: {output_path}")
            return exit_code
        except (OSError, ValueError, RuntimeError) as error:
            runtime.log(f"error: {name}: {error}")
            with console_log.open("a", encoding="utf-8") as log_file:
                log_file.write(f"\n--- error ---\n{error}\n")
            return 1
        finally:
            if temporary_workspace is not None:
                try:
                    temporary_workspace.cleanup()
                except OSError as error:
                    runtime.log(f"warning: could not remove workspace {temporary_workspace.name}: {error}")


def run(
    options: argparse.Namespace,
    *,
    model: str,
    config_path: Path,
    mini_root: Path,
    environment: dict[str, str],
) -> int:
    """Run a single case or a collection of cases with bounded concurrency."""
    task_dir = options.task_dir.expanduser().resolve()
    if not task_dir.is_dir():
        runtime.log(f"error: task directory not found: {task_dir}")
        return 1
    try:
        runtime.check_environment()
        case_dirs = [task_dir] if options.workers is None else runtime.discover_case_dirs(task_dir)
        inputs = [input_path for case_dir in case_dirs for input_path in runtime.find_input_files(case_dir)]
        if not inputs:
            raise ValueError(f"no input JSON found under {task_dir}")
    except (OSError, RuntimeError, ValueError) as error:
        runtime.log(f"error: {error}")
        return 1

    def run_case(input_path: Path) -> int:
        return process_input(
            input_path, options=options, model=model, config_path=config_path,
            mini_root=mini_root, environment=environment,
        )

    with ThreadPoolExecutor(max_workers=options.workers or 1) as pool:
        results = list(pool.map(run_case, inputs))
    return 1 if any(results) else 0
