import csv
import json
from math import pi
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from OCP.BRep import BRep_Builder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopoDS import TopoDS_Compound

from step_inspector import inspect_step, scan


class Inspection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.box = BRepPrimAPI_MakeBox(10, 20, 30)

    def export(self, shape):
        path = self.root / "bracket.step"
        writer = STEPControl_Writer()
        self.assertEqual(writer.Transfer(shape, STEPControl_AsIs), IFSelect_RetDone)
        self.assertEqual(writer.Write(str(path)), IFSelect_RetDone)
        return path

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "step_inspector", str(self.root),
                               *args], capture_output=True, text=True)

    def test_box(self):
        row = inspect_step(self.export(self.box.Shape()))
        self.assertEqual(row["status"], "ok")
        self.assertEqual((row["faces"], row["edges"]), (6, 12))
        for key, expected in dict(x_mm=10, y_mm=20, z_mm=30,
                                  area_mm2=2200, volume_mm3=6000).items():
            self.assertAlmostEqual(row[key], expected, places=5)

    def test_cylinder(self):
        r = inspect_step(self.export(BRepPrimAPI_MakeCylinder(4, 8).Shape()))
        self.assertAlmostEqual(r["volume_mm3"], pi * 128, places=4)

    def test_surface(self):
        row = inspect_step(self.export(self.box.TopFace()))
        self.assertIn("no_solid", row["issues"])
        self.assertNotIn("volume_mm3", row)

    def test_multiple(self):
        compound = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(compound)
        builder.Add(compound, self.box.Shape())
        builder.Add(compound, BRepPrimAPI_MakeBox(2, 3, 4).Shape())
        row = inspect_step(self.export(compound))
        self.assertIn("multiple_solids", row["issues"])
        self.assertNotIn("volume_mm3", row)

    def test_partial(self):
        p = self.export(self.box.Shape())
        p.write_bytes(p.read_bytes().split(b"END-ISO-10303-21;")[0])
        r = inspect_step(p)
        self.assertIn("missing_end_marker", r["issues"])
        self.assertNotIn("volume_mm3", r)

    def test_duplicate(self):
        p = self.export(self.box.Shape())
        (self.root / "sub").mkdir()
        shutil.copy(p, self.root / "sub/copy.STP")
        (self.root / "ignore.txt").touch()
        rows = list(scan(self.root))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["duplicate_of"], p.name)

    def test_error_and_continue(self):
        (self.root / "bad.stp").write_text("invalid")
        self.export(self.box.Shape())
        p = self.cli()
        self.assertEqual(p.returncode, 1)
        self.assertEqual([r["status"] for r in json.loads(p.stdout)], ["error", "ok"])

    def test_csv_safety(self):
        self.export(self.box.Shape()).rename(self.root / "=1+1.stp")
        p = self.cli("--format", "csv")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(next(csv.DictReader(p.stdout.splitlines()))["file"], "'=1+1.stp")

    def test_empty(self):
        self.assertEqual(self.cli().returncode, 2)
