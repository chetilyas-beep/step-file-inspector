"""Build a fresh, synthetic intake batch and inspect it without a network."""
import argparse
from pathlib import Path
import shutil

from OCP.BRep import BRep_Builder
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.TopoDS import TopoDS_Compound
from OCP.gp import gp_Pnt

from step_inspector import scan


def create_batch(folder):
    """Fail before writing if the target directory already exists."""
    folder = Path(folder)
    folder.mkdir()
    plate = BRepPrimAPI_MakeBox(10, 20, 30)
    pair = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(pair)
    builder.Add(pair, plate.Shape())
    builder.Add(pair, BRepPrimAPI_MakeBox(gp_Pnt(40, 0, 0), 2, 3, 4).Shape())
    for name, shape in [("01-block.step", plate.Shape()),
                        ("03-face.stp", plate.TopFace()),
                        ("04-pair.step", pair)]:
        writer = STEPControl_Writer()
        if writer.Transfer(shape, STEPControl_AsIs) != IFSelect_RetDone:
            raise RuntimeError(f"Transfer failed for {name}")
        if writer.Write(str(folder / name)) != IFSelect_RetDone:
            raise RuntimeError(f"Write failed for {name}")
    shutil.copyfile(folder / "01-block.step", folder / "02-copy.STP")
    (folder / "05-broken.step").write_bytes(b"Truncated example\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", help="new folder, created by the demo")
    args = parser.parse_args()
    dest = Path(args.folder)
    if dest.exists():
        parser.error("Choose a new folder. Existing files will never be replaced.")
    create_batch(dest)
    rows = list(scan(dest))
    if [r["status"] for r in rows] != ["ok", "ok", "review", "review", "error"]:
        raise SystemExit("Unexpected inspection results. Check the installed CAD kernel.")
    print("Generated five examples. Run step-inspector on the folder to export a report.")
