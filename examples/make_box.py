"""Create a disposable, known-size STEP fixture in the working directory."""
from pathlib import Path
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

target = Path("box.step")
if target.exists():
    raise SystemExit("box.step already exists")
writer = STEPControl_Writer()
if writer.Transfer(BRepPrimAPI_MakeBox(10, 20, 30).Shape(), STEPControl_AsIs) != IFSelect_RetDone:
    raise SystemExit("Transfer failed")
if writer.Write(str(target)) != IFSelect_RetDone:
    raise SystemExit("Write failed")
