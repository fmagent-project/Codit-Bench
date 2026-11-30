import json
import tempfile
import unittest
from pathlib import Path

from codit_bench import evaluation_runtime as runtime


class EvaluationRuntimeTests(unittest.TestCase):
    def test_missing_report_is_empty_only_when_explicitly_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            self.assertEqual(
                runtime.read_candidate(workspace, empty_if_missing=True), {"bugs": []},
            )
            with self.assertRaisesRegex(RuntimeError, "did not write"):
                runtime.read_candidate(workspace)

    def test_invalid_report_is_not_replaced_with_empty_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            path = workspace / runtime.RESULT_FILE
            for report in ('invalid', '{"bugs": [{"bug_func": [], "bug_desc": "bad"}]}'):
                path.write_text(report, encoding="utf-8")
                with self.assertRaises((ValueError, RuntimeError)):
                    runtime.read_candidate(workspace, empty_if_missing=True)
            path.write_text(json.dumps({"bugs": [
                {"bug_func": ["mod::func"], "bug_desc": " confirmed "},
            ]}), encoding="utf-8")
            self.assertEqual(
                runtime.read_candidate(workspace)["bugs"][0]["bug_desc"], "confirmed",
            )
