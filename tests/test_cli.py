import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import evaluation


class EvaluationCliTests(unittest.TestCase):
    def test_missing_submodule_fails_before_starting_agent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(evaluation, "ROOT", root), \
                 patch.object(evaluation.runner, "resolve_model", return_value="test"), \
                 patch.object(evaluation.runner, "run") as run:
                self.assertEqual(evaluation.main([str(root)]), 1)
            run.assert_not_called()

    def test_registered_checkout_initializes_submodule_before_running(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".git").mkdir()

            def initialize(command, **kwargs):
                self.assertEqual(command, ["git", "submodule", "update", "--init", "--recursive", "mini-swe-agent"])
                self.assertEqual(kwargs["cwd"], root)
                script = root / "mini-swe-agent/src/minisweagent/run/mini.py"
                script.parent.mkdir(parents=True)
                script.write_text("", encoding="utf-8")
                return SimpleNamespace(returncode=0)

            with patch.object(evaluation, "ROOT", root), \
                 patch.object(evaluation.subprocess, "run", side_effect=initialize) as initialize_run, \
                 patch.object(evaluation.runner, "resolve_model", return_value="test"), \
                 patch.object(evaluation.runner, "run", return_value=0) as run:
                self.assertEqual(evaluation.main([str(root)]), 0)
            initialize_run.assert_called_once()
            run.assert_called_once()

    def test_failed_submodule_initialization_does_not_start_agent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".git").mkdir()
            with patch.object(evaluation, "ROOT", root), \
                 patch.object(evaluation.subprocess, "run", return_value=SimpleNamespace(returncode=1)), \
                 patch.object(evaluation.runner, "run") as run:
                self.assertEqual(evaluation.main([str(root)]), 1)
            run.assert_not_called()

    def test_help_lists_evaluation_options(self):
        import contextlib
        import io

        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as exited:
            evaluation.main(["--help"])
        self.assertEqual(exited.exception.code, 0)
        for option in ("--workers", "--config"):
            self.assertIn(option, output.getvalue())


if __name__ == "__main__":
    unittest.main()
