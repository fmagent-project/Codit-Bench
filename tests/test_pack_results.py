import json
import tempfile
import unittest
from pathlib import Path

from pack_results import pack_results


class PackResultsTests(unittest.TestCase):
    def write_case(self, root: Path, issue: int, *, with_output: bool = True) -> Path:
        case = root / "owner_repo" / str(issue)
        inputs = case / "input"
        inputs.mkdir(parents=True)
        (inputs / f"owner_repo_{issue}_input.json").write_text(json.dumps({
            "repo": "https://github.com/owner/repo", "bug_issue": issue,
        }), encoding="utf-8")
        output = case / "mini-model/run2" / f"owner_repo_{issue}_output.json"
        if with_output:
            output.parent.mkdir(parents=True)
            output.write_text(json.dumps({"bugs": [
                {"bug_func": ["mod::func", "mod::func"], "bug_desc": " 缺陷 "},
            ]}), encoding="utf-8")
            (output.parent / f"owner_repo_{issue}_trajectory.json").write_text("private trace", encoding="utf-8")
        return output

    def test_pack_only_selected_run_and_normalize_reports_deterministically(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = self.write_case(root / "cases", 1)
            second = self.write_case(root / "cases", 2)
            self.write_case(root / "cases", 3, with_output=False)
            second.write_text('{"bugs": []}', encoding="utf-8")
            other = first.parents[2] / "mini-other" / first.name
            other.parent.mkdir()
            other.write_text("invalid unrelated run", encoding="utf-8")
            output = root / "result.jsonl"
            self.assertEqual(pack_results(root / "cases", Path("mini-model/run2"), output), 2)
            records = [json.loads(line) for line in output.read_text().splitlines()]
            self.assertEqual(records, [
                {"repo": "owner/repo", "bug_issue": 1, "result": {"bugs": [
                    {"bug_func": ["mod::func"], "bug_desc": "缺陷"},
                ]}},
                {"repo": "owner/repo", "bug_issue": 2, "result": {"bugs": []}},
            ])
            before = output.read_bytes()
            pack_results(root / "cases", Path("mini-model/run2"), output)
            self.assertEqual(output.read_bytes(), before)

    def test_invalid_report_preserves_existing_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_case(root / "cases", 1)
            invalid = self.write_case(root / "cases", 2)
            invalid.write_text('{"bugs": [{"bug_func": []}]}', encoding="utf-8")
            output = root / "result.jsonl"
            output.write_text("existing", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                pack_results(root / "cases", Path("mini-model/run2"), output)
            self.assertEqual(output.read_text(), "existing")

    def test_empty_run_and_unsafe_run_directory_are_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_case(root / "cases", 1, with_output=False)
            for run_dir in (Path("mini-model/run2"), Path("../outside"), Path("/absolute"), Path("input")):
                with self.subTest(run_dir=run_dir), self.assertRaises((ValueError, RuntimeError)):
                    pack_results(root / "cases", run_dir, root / "result.jsonl")
            self.assertFalse((root / "result.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
