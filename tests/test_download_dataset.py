import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import download_dataset


class DownloadDatasetCliTests(unittest.TestCase):
    def test_download_defaults_and_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "cases"
            for arguments, filename, revision in (
                ([], "data/test.jsonl", None),
                (["--filename", "data/release.jsonl", "--revision", "v1"], "data/release.jsonl", "v1"),
            ):
                with self.subTest(arguments=arguments), \
                     patch.object(download_dataset, "download_dataset", return_value=500) as download, \
                     contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(download_dataset.main([
                        str(destination), *arguments,
                    ]), 0)
                download.assert_called_once_with(
                    "FM-Agent/Codit-Bench", destination.resolve(), filename=filename, revision=revision,
                )
                self.assertIn("500", output.getvalue())

    def test_download_failure_returns_nonzero_with_actionable_message(self):
        with patch.object(download_dataset, "download_dataset", side_effect=RuntimeError("cannot download dataset")), \
             contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(download_dataset.main(["cases"]), 1)
        self.assertIn("cannot download dataset", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
