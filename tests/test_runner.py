import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from codit_bench import runner as mini_swe_agent


class MiniSweAgentTests(unittest.TestCase):
    def test_resolve_model_prefers_cli_then_config(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.yaml"
            config.write_text("model:\n  model_name: openai/from-config\n", encoding="utf-8")
            self.assertEqual(
                mini_swe_agent.resolve_model(None, config),
                "openai/from-config",
            )
            self.assertEqual(mini_swe_agent.output_model_name("openai/from-config"), "from-config")
            self.assertEqual(
                mini_swe_agent.resolve_model("openai/from-cli", config),
                "openai/from-cli",
            )
            empty_config = Path(directory) / "empty.yaml"
            empty_config.write_text("model: {}\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "model.model_name"):
                mini_swe_agent.resolve_model(None, empty_config)

    def test_adapter_imports_without_core_agent_module(self):
        script = (
            "import sys\n"
            "class BlockCore:\n"
            "    def find_spec(self, fullname, path=None, target=None):\n"
            "        if fullname == 'CoReAgent' or fullname.startswith('CoReAgent.'):\n"
            "            raise ImportError('CoReAgent must not be imported')\n"
            "sys.meta_path.insert(0, BlockCore())\n"
            "from codit_bench import runner as mini_swe_agent\n"
            "assert mini_swe_agent.output_model_name('provider/test') == 'test'\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", script],
            cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_task_includes_required_graph_and_supplied_spec(self):
        record = {"call_graph": {"nodes": [{"id": "module::function"}]}, "graph_spec": "expected behavior"}
        with_spec = mini_swe_agent.build_task(record)
        self.assertIn('"id": "module::function"', with_spec)
        self.assertIn("expected behavior", with_spec)
        for invalid in ({}, {"call_graph": None}, {"call_graph": []}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "call_graph"):
                mini_swe_agent.build_task(invalid)

    def test_template_matches_core_prompt_and_keeps_task_placeholder(self):
        config = yaml.safe_load(
            (Path(__file__).resolve().parents[1] / "bugfind.yaml").read_text(encoding="utf-8")
        )
        template = config["agent"]["instance_template"]
        self.assertIn("{{task}}", template)
        self.assertIn("Report well-supported bugs", template)
        self.assertIn('"bugs": []', template)
        self.assertIn("Do not run tests or execute code", template)
        self.assertTrue(template.startswith("You are a bug-finding agent."))

    def test_process_input_runs_isolated_mini_and_saves_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case = root / "owner_repo" / "case" / "input"
            case.mkdir(parents=True)
            input_path = case / "owner_repo_case_input.json"
            input_path.write_text(json.dumps({
                "repo": "https://example.com/owner/repo.git",
                "buggy_commit": "deadbeef",
                "call_graph": {"nodes": []},
                "graph_spec": "expected behavior",
            }), encoding="utf-8")
            options = mini_swe_agent.parse_arguments([
                str(input_path.parents[1]), "--repos-dir", str(root / ".repos"),
            ])
            config_path = root / "config.yaml"
            config_path.write_text("", encoding="utf-8")
            mini_root = root / "mini-swe-agent"
            mini_root.mkdir()
            environment = {"BUG_FIND_AGENT": "mini-swe-agent", "VIRTUAL_ENV": "/outer/.venv", "PYTHONPATH": "/existing"}
            worktree = None

            def export_snapshot(_store, _commit, path):
                nonlocal worktree
                worktree = path

            def run_streaming(command, *, case_log_path, env, header, **_kwargs):
                self.assertNotIn("VIRTUAL_ENV", env)
                self.assertEqual(env["PYTHONPATH"], str((mini_root / "src").resolve()) + mini_swe_agent.os.pathsep + "/existing")
                self.assertIn(shlex.join(command), header)
                self.assertNotIn("--- task ---", header)
                self.assertEqual(
                    command[:3],
                    [sys.executable, "-m", "minisweagent.run.mini"],
                )
                self.assertIn("--exit-immediately", command)
                self.assertEqual(command[command.index("-c") + 1], str(config_path.resolve()))
                self.assertEqual(
                    command[command.index("-t") + 1],
                    mini_swe_agent.build_task(json.loads(input_path.read_text())),
                )
                self.assertEqual(command[-2:], ["-t", command[-1]])
                trajectory_path = Path(command[command.index("-o") + 1])
                trajectory_path.write_text(json.dumps({"info": {"submission": ""}}), encoding="utf-8")
                assert worktree is not None
                self.assertTrue(worktree.name.startswith("mini-"))
                self.assertEqual(worktree.parent, (root / ".repos").resolve())
                self.assertFalse((worktree / ".git").exists())
                (worktree / "core_result.json").write_text(
                    '{"bugs": [{"bug_func": ["module::function"], "bug_desc": "confirmed"}]}\n',
                    encoding="utf-8",
                )
                case_log_path.write_text("mini output\n", encoding="utf-8")
                return 0

            with patch.object(mini_swe_agent.runtime, "ensure_store", return_value=root / "store.git"), \
                 patch.object(mini_swe_agent.runtime, "export_snapshot", side_effect=export_snapshot), \
                 patch.object(mini_swe_agent, "run_mini_streaming", side_effect=run_streaming):
                result = mini_swe_agent.process_input(
                    input_path,
                    options=options,
                    model="openai/test-model",
                    config_path=config_path,
                    mini_root=mini_root,
                    environment=environment,
                )

            output_dir = input_path.parents[1] / "mini-test-model"
            self.assertEqual(result, 0)
            self.assertEqual(
                json.loads((output_dir / "owner_repo_case_output.json").read_text()),
                {"bugs": [{"bug_func": ["module::function"], "bug_desc": "confirmed"}]},
            )
            self.assertIn("mini output", (output_dir / "owner_repo_case_agent.log").read_text())
            self.assertTrue((output_dir / "owner_repo_case_trajectory.json").is_file())
            self.assertFalse(worktree.exists())

    def test_mini_streaming_supplies_terminal_input_and_logs_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "agent.log"
            code = mini_swe_agent.run_mini_streaming(
                [sys.executable, "-c", "import sys; print(sys.stdin.isatty()); print('diagnostic', file=sys.stderr)"],
                cwd=root, case_log_path=log, header="header\n", env={},
            )
            self.assertEqual(code, 0)
            self.assertIn("True\n", log.read_text(encoding="utf-8"))
            self.assertIn("diagnostic", log.read_text(encoding="utf-8"))

    def test_limits_export_fixed_empty_report_without_parsing_stdout(self):
        for status, write_report, expected in (
            ("LimitsExceeded", False, 0),
            ("LimitsExceeded", True, 1),
            ("Submitted", False, None),
            ("RuntimeError", False, None),
        ):
            with self.subTest(status=status, write_report=write_report), \
                 tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                inputs = root / "case" / "input"
                inputs.mkdir(parents=True)
                input_path = inputs / "repo_issue_input.json"
                input_path.write_text(json.dumps({
                    "repo": "owner/repo", "buggy_commit": "deadbeef",
                    "call_graph": {"nodes": []},
                }), encoding="utf-8")
                options = mini_swe_agent.parse_arguments([
                    str(inputs.parent), "--repos-dir", str(root / ".repos"),
                ])
                workspaces = []

                def export(_store, _commit, destination):
                    workspaces.append(destination)

                def execute(command, **kwargs):
                    trajectory = Path(command[command.index("-o") + 1])
                    trajectory.write_text(json.dumps({"info": {
                        "exit_status": status,
                        "submission": '{"bugs": [{"bug_func": ["wrong"], "bug_desc": "example"}]}',
                    }}), encoding="utf-8")
                    if write_report:
                        (workspaces[0] / "core_result.json").write_text(json.dumps({"bugs": [
                            {"bug_func": ["real::func"], "bug_desc": "real report"},
                        ]}), encoding="utf-8")
                    kwargs["case_log_path"].write_text('User prompt example: {"bugs": []}', encoding="utf-8")
                    return 0

                with patch.object(mini_swe_agent.runtime, "ensure_store", return_value=root), \
                     patch.object(mini_swe_agent.runtime, "export_snapshot", side_effect=export), \
                     patch.object(mini_swe_agent, "run_mini_streaming", side_effect=execute):
                    result = mini_swe_agent.process_input(
                        input_path, options=options, model="test", config_path=root / "config.yaml",
                        mini_root=root, environment={},
                    )
                output = inputs.parent / "mini-test" / "repo_issue_output.json"
                if expected is None:
                    self.assertEqual(result, 1)
                    self.assertFalse(output.exists())
                else:
                    self.assertEqual(result, 0)
                    self.assertEqual(len(json.loads(output.read_text())["bugs"]), expected)

    def test_export_snapshot_has_commit_contents_without_git_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = root / "repository"
            repository.mkdir()
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
            (repository / "source.txt").write_text("committed", encoding="utf-8")
            subprocess.run(["git", "-C", str(repository), "add", "source.txt"], check=True)
            subprocess.run([
                "git", "-C", str(repository), "-c", "user.name=Test",
                "-c", "user.email=test@example.com", "commit", "-qm", "snapshot",
            ], check=True)
            (repository / "source.txt").write_text("uncommitted", encoding="utf-8")
            destination = root / "snapshot"
            destination.mkdir()
            mini_swe_agent.runtime.export_snapshot(repository, "HEAD", destination)
            self.assertEqual((destination / "source.txt").read_text(), "committed")
            self.assertFalse((destination / ".git").exists())


if __name__ == "__main__":
    unittest.main()
