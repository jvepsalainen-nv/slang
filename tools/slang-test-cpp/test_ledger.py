import json
from pathlib import Path
import tempfile
import unittest

from ledger import ledger


class ConsoleLedgerTests(unittest.TestCase):
    def test_worker_stderr_can_quote_verdicts(self):
        message = {"pid": 42, "omitted_bytes": 17,
                   "text": "native diagnostic\u2028FAILED test: 'quoted-case' while reading a file"}
        stderr = "test-server stderr " + json.dumps(message, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            (directory/"run.log").write_text(
                f"passed test: 'left' {stderr}{stderr}failed(pending retry) 'right' \n"
                "test-server stderr unavailable: FAILED test: 'right' \n",
                encoding="utf-8")
            rows = ledger(directory)
        self.assertEqual(set(rows), {"left", "right"})
        self.assertEqual(rows["left"]["reports"], ["pass"])
        self.assertEqual(rows["right"]["reports"], ["pending-failure", "fail"])


if __name__ == "__main__":
    unittest.main()
