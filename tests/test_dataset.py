import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from codit_bench.dataset import download_dataset, materialize_dataset
from codit_bench.runner import build_task


class DatasetTests(unittest.TestCase):
    def record(self, issue: int = 12) -> dict:
        return {
            "repo": "owner/repo",
            "buggy_commit": "1234567",
            "bug_issue": issue,
            "solve_pr": 99,
            "call_graph": {"nodes": [{"id": "source::func"}], "edges": []},
            "graph_spec": "intended behavior",
        }

    def write_jsonl(self, root: Path, records: list[dict]) -> Path:
        path = root / "test.jsonl"
        path.write_text(
            "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8",
        )
        return path

    def test_materialize_preserves_input_and_excludes_oracle_from_files_and_task(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = self.record()
            source = self.write_jsonl(root, [record])
            cases = root / "cases"
            self.assertEqual(materialize_dataset(source, cases), 1)
            path = cases / "owner_repo/12/input/owner_repo_12_input.json"
            inputs = json.loads(path.read_text())
            self.assertEqual(inputs, {**record, "repo": "https://github.com/owner/repo"})
            self.assertFalse(list(cases.rglob("*oracle*")))
            for hidden in ("hidden symptom", "hidden root cause"):
                self.assertNotIn(hidden, build_task(inputs))
            self.assertEqual(materialize_dataset(source, cases), 1)

    def test_invalid_records_do_not_materialize_partial_dataset(self):
        for change in (
            {"bug_issue": ".."},
            {"bug_issue": True},
            {"bug_issue": 0},
            {"solve_pr": -1},
            {"solve_pr": "99"},
            {"repo": "../repo"},
            {"repo": "owner/.."},
            {"buggy_commit": "--config=bad"},
            {"call_graph": "invalid"},
            {"root_cause": "private answer"},
            {"oracle": {"bug_func": ["private function"]}},
            {"bug_desc": "legacy oracle"},
        ):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = self.write_jsonl(root, [self.record(), {**self.record(13), **change}])
                with self.assertRaises(ValueError):
                    materialize_dataset(source, root / "cases")
                self.assertFalse((root / "cases").exists())

    def test_repository_underscores_are_preserved_in_source_url(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = {**self.record(), "repo": "owner/my_repo_name"}
            source = self.write_jsonl(root, [record])
            self.assertEqual(materialize_dataset(source, root / "cases"), 1)
            path = root / "cases/owner_my_repo_name/12/input/owner_my_repo_name_12_input.json"
            inputs = json.loads(path.read_text())
            self.assertEqual(inputs["repo"], "https://github.com/owner/my_repo_name")

    def test_duplicate_and_conflicting_cases_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            record = self.record()
            source = self.write_jsonl(root, [record, record])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                materialize_dataset(source, root / "cases")
            self.assertFalse((root / "cases").exists())
            self.write_jsonl(root, [record])
            materialize_dataset(source, root / "cases")
            self.write_jsonl(root, [{**record, "graph_spec": "different"}])
            with self.assertRaisesRegex(ValueError, "different"):
                materialize_dataset(source, root / "cases")
            path = root / "cases/owner_repo/12/input/owner_repo_12_input.json"
            self.assertEqual(json.loads(path.read_text())["graph_spec"], record["graph_spec"])

    def test_dataset_update_rejects_removed_cases_without_changing_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases = root / "cases"
            source = self.write_jsonl(root, [self.record(12), self.record(13)])
            materialize_dataset(source, cases)
            result = cases / "owner_repo/12/run1/owner_repo_12_output.json"
            result.parent.mkdir()
            result.write_text('{"bugs": []}\n', encoding="utf-8")
            original = {path: path.read_bytes() for path in cases.rglob("*") if path.is_file()}

            self.write_jsonl(root, [self.record(13), self.record(14)])
            with self.assertRaisesRegex(ValueError, "absent from dataset.*use a new cases directory"):
                materialize_dataset(source, cases)

            self.assertEqual(
                {path: path.read_bytes() for path in cases.rglob("*") if path.is_file()}, original,
            )
            self.assertEqual(materialize_dataset(source, root / "new-cases"), 2)

    def test_download_uses_explicit_huggingface_dataset_and_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.write_jsonl(root, [self.record()])
            with patch("codit_bench.dataset.hf_hub_download", return_value=str(source)) as download:
                self.assertEqual(download_dataset(
                    "FM-Agent/Codit-Bench", root / "cases", filename="data/test.jsonl", revision="v1",
                ), 1)
            download.assert_called_once_with(
                repo_id="FM-Agent/Codit-Bench", repo_type="dataset", filename="data/test.jsonl", revision="v1",
            )

    def test_download_failure_identifies_dataset_and_keeps_destination_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            cases = Path(directory) / "cases"
            with patch("codit_bench.dataset.hf_hub_download", side_effect=httpx.ConnectError("offline")):
                with self.assertRaisesRegex(RuntimeError, "FM-Agent/Codit-Bench"):
                    download_dataset("FM-Agent/Codit-Bench", cases)
            self.assertFalse(cases.exists())


if __name__ == "__main__":
    unittest.main()
