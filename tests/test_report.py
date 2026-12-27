import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from examples.demo_batch import create_batch
from step_inspector import markdown, scan, triage


class Summary(unittest.TestCase):
    def test_data_minimization(self):
        raw = [dict(file="owner@example.org/secret.step", status="review",
                    sha256="sensitive", issues=["no_solid", "private|note"],
                    x_mm=98765, volume_mm3=54321, future_field="untested")]
        for output in [markdown(raw), json.dumps(list(triage(raw)))]:
            for token in ["owner", "secret", "sensitive", "private", "98765",
                          "54321", "untested"]:
                self.assertNotIn(token, output)
            self.assertIn("other_issue", output)
            self.assertIn("no_solid", output)
        self.assertEqual(raw[0]["issues"][1], "private|note")

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(ValueError):
            markdown([dict(file="a", status="unknown", issues=[])])

    def test_conflicting_status_is_rejected(self):
        with self.assertRaises(ValueError):
            markdown([dict(file="a", status="ok", issues=["open_shell"])])

    def test_duplicate_does_not_override_error(self):
        rows = [dict(file="a", status="error", issues=["read_failed"]),
                dict(file="b", duplicate_of="a", status="error", issues=["read_failed"])]
        result = list(triage(rows))
        self.assertEqual(result[1]["duplicate_of"], "F001")
        self.assertEqual(result[1]["status"], "error")
        self.assertIn("fresh STEP", result[1]["action"])

    def test_demo_report_and_cli(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "synthetic"
            create_batch(folder)
            with self.assertRaises(FileExistsError):
                create_batch(folder)
            rows = list(scan(folder))
            self.assertEqual([r["status"] for r in rows],
                             ["ok", "ok", "review", "review", "error"])
            self.assertEqual(rows[1]["duplicate_of"], rows[0]["file"])
            for row in rows[2:]:
                self.assertNotIn("volume_mm3", row)
            expected = Path(__file__).resolve().parents[1] / "examples" / "REPORT.md"
            self.assertEqual(markdown(rows), expected.read_text(encoding="utf-8"))
            for fmt in ["triage", "markdown"]:
                p = subprocess.run([sys.executable, "-m", "step_inspector",
                                    str(folder), "--format", fmt], capture_output=True)
                self.assertEqual(p.returncode, 1, p.stderr)
                output = p.stdout.decode("utf-8")
                self.assertNotIn("01-block", output)
                if fmt == "triage":
                    self.assertEqual(json.loads(output), list(triage(rows)))
                else:
                    self.assertEqual(output, markdown(rows))
