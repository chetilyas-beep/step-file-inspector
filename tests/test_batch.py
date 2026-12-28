"""Limits, child failures and private report generation, using synthetic inputs."""
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

from examples.demo_batch import create_batch
from step_inspector import html_report, inspect_step, markdown, scan, triage


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "step_inspector",
                               str(self.root), *args], capture_output=True, timeout=90)

    def test_drilled_spacers(self):
        # The cutter overhangs both ends to avoid coplanar Boolean inputs.
        axis = gp_Ax2(gp_Pnt(0, 0, -1), gp_Dir(0, 0, 1))
        expected = {}
        for index, (outer, inner, height) in enumerate([(10, 4, 12), (25, 24, 80), (5, 1, 2)]):
            blank = BRepPrimAPI_MakeCylinder(outer, height).Shape()
            drill = BRepPrimAPI_MakeCylinder(axis, inner, height + 2).Shape()
            part = BRepAlgoAPI_Cut(blank, drill).Shape()
            writer = STEPControl_Writer()
            name = f"spacer-{index}.step"
            self.assertEqual(writer.Transfer(part, STEPControl_AsIs), IFSelect_RetDone)
            self.assertEqual(writer.Write(str(self.root / name)), IFSelect_RetDone)
            end = math.pi * (outer**2 - inner**2)
            walls = 2 * math.pi * (outer + inner) * height
            expected[name] = (end * height, 2 * end + walls)
        rows = list(scan(self.root))
        self.assertEqual(len(rows), len(expected))
        for row in rows:
            self.assertEqual(row["status"], "ok")
            volume, area = expected[row["file"]]
            self.assertAlmostEqual(row["volume_mm3"], volume, places=5)
            self.assertAlmostEqual(row["area_mm2"], area, places=5)

    def test_metre_export_is_normalized_to_mm(self):
        folder = self.root / "units"
        create_batch(folder)
        box = folder / "01-block.step"
        data = box.read_bytes()
        self.assertEqual(data.count(b"SI_UNIT(.MILLI.,.METRE.)"), 1)
        box.write_bytes(data.replace(b"SI_UNIT(.MILLI.,.METRE.)", b"SI_UNIT($,.METRE.)"))
        row = inspect_step(box)
        self.assertEqual(row["status"], "ok")
        for key, value in (("x_mm", 10000), ("area_mm2", 2.2e9), ("volume_mm3", 6e12)):
            self.assertTrue(math.isclose(row[key], value, rel_tol=1e-9), row)

    def test_isolation_matches_in_process(self):
        folder = self.root / "nested folder"
        create_batch(folder)
        (folder / "01-block.step").rename(folder / "01-café.step")
        proc = self.cli("--timeout", "30")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        rows = json.loads(proc.stdout)
        self.assertEqual(rows, list(scan(self.root)))
        self.assertEqual(rows[1]["duplicate_of"], "nested folder/01-café.step")
        self.assertEqual(rows[-1]["status"], "error")

    def test_timeout_and_crash_do_not_lose_the_next_row(self):
        names = ["a.stp", "b.STEP", "c.stp"]
        for name in names:
            (self.root / name).touch()
        good = dict(file=names[-1], status="ok", issues=[], volume_mm3=2)
        results = [subprocess.TimeoutExpired("reader", 1),
                   subprocess.CompletedProcess([], -11, stdout=b"partial"),
                   subprocess.CompletedProcess([], 0, stdout=json.dumps(good).encode())]
        with patch("step_inspector.core.subprocess.run", side_effect=results):
            rows = list(scan(self.root, timeout=1))
        self.assertEqual([r["file"] for r in rows], names)
        self.assertEqual([r["issues"] for r in rows], [["reader_timeout"], ["worker_failed"], []])
        self.assertEqual(rows[-1], good)
        for row in rows[:2]:
            self.assertEqual(row["status"], "error")
            self.assertNotIn("volume_mm3", row)
        self.assertIn("longer timeout", markdown(rows))
        self.assertIn("stopped unexpectedly", html_report(rows))

    def test_real_process_timeout(self):
        (self.root / "test.step").touch()
        row, = scan(self.root, timeout=0.000001)
        self.assertEqual(row["issues"], ["reader_timeout"])

    def test_unusable_worker_output_is_flagged(self):
        (self.root / "a.stp").touch()
        for payload in (b"", b"truncated", b"[]", b'{"file":"wrong","status":"ok","issues":[]}'):
            with self.subTest(payload=payload), patch(
                "step_inspector.core.subprocess.run",
                return_value=subprocess.CompletedProcess([], 0, stdout=payload)
            ):
                row, = scan(self.root, timeout=10)
                self.assertEqual(row["issues"], ["worker_failed"])
        with patch("step_inspector.core.subprocess.run", side_effect=OSError("private")):
            row, = scan(self.root, timeout=1)
            self.assertEqual(row["issues"], ["worker_unavailable"])
            self.assertNotIn("private", str(row))

    def test_size_limit_before_reader_and_hash(self):
        (self.root / "a.step").write_bytes(b"12345")
        (self.root / "b.stp").write_bytes(b"1234")
        with patch("step_inspector.core._isolated",
                   return_value=dict(file="b.stp", status="error", issues=["read_failed"])) as reader:
            first, second = scan(self.root, timeout=5, max_bytes=4)
        reader.assert_called_once_with(self.root / "b.stp", 5)
        self.assertEqual(first, dict(file="a.step", status="error", issues=["file_too_large"]))
        self.assertEqual(second["file"], "b.stp")
        proc = self.cli("--max-bytes", "3", "--format", "triage")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual([r["issues"] for r in json.loads(proc.stdout)],
                         [["file_too_large"], ["file_too_large"]])

    def test_invalid_limits(self):
        for key, invalid in (("timeout", [False, -1, 0, "1", float("nan"), float("inf")]),
                             ("max_bytes", [True, 0, -1, 1.5])):
            for value in invalid:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    list(scan(self.root, **{key: value}))
        for option, value in (("--timeout", "nan"), ("--timeout", "0"),
                              ("--max-bytes", "0"), ("--max-bytes", "1.1")):
            proc = self.cli(option, value)
            self.assertEqual(proc.returncode, 2)
            self.assertIn(option.encode(), proc.stderr)
            self.assertEqual(proc.stdout, b"")

    def test_html_uses_only_compact_fields(self):
        data = [
            dict(file="private-name.stp", sha256="secret-digest", status="ok", issues=[]),
            dict(file="other.stp", duplicate_of="private-name.stp", status="review",
                 issues=["<script>untrusted</script>", "no_solid"], area_mm2=1234567),
        ]
        page = html_report(iter(data))
        for token in ("private-name", "other.stp", "secret-digest", "untrusted",
                      "1234567", "<script", "http://", "https://"):
            self.assertNotIn(token, page)
        self.assertIn("Same bytes as F001", page)
        self.assertIn("Repeated exports (1)", page)
        self.assertIn("Review or error (1)", page)
        self.assertIn("default-src 'none'", page)
        self.assertIn('class="review copy"', page)
        self.assertIn("other_issue", page)
        self.assertIn(list(triage(data))[1]["action"], page)
        with self.assertRaises(ValueError):
            html_report([dict(file="a", status="<script>", issues=[])])

    def test_html_cli(self):
        (self.root / "hidden.step").write_bytes(b"broken")
        proc = self.cli("--format", "html")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        page = proc.stdout.decode("utf-8")
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertNotIn("hidden.step", page)
        self.assertIn("1 failed", page)
        self.assertIn('id="copies" disabled', page)
        self.assertIn('id="flagged"', page)
