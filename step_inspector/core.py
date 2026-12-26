"""One report per file, including transfer and validation failures."""
from pathlib import Path
import hashlib
import math


def inspect_step(path):
    """Inspect one STEP file. Length, area and volume use mm, mm² and mm³."""
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRep import BRep_Tool
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopExp import TopExp, TopExp_Explorer
    from OCP.TopTools import TopTools_IndexedMapOfShape
    from OCP.TopAbs import (TopAbs_SOLID, TopAbs_SHELL, TopAbs_FACE,
                            TopAbs_EDGE, TopAbs_VERTEX)

    path = Path(path)
    row = dict(file=path.name, status="error", issues=[])
    issues = row["issues"]
    try:
        with path.open("rb") as stream:
            row["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            stream.seek(max(0, stream.tell() - 65536))
            if b"END-ISO-10303-21;" not in stream.read().upper():
                issues.append("missing_end_marker")
        reader = STEPControl_Reader()
        if reader.ReadFile(str(path)) != IFSelect_RetDone:
            issues.append("read_failed")
            return row
        if not reader.WS().ModelCheckList(False).IsEmpty(True):
            issues.append("step_syntax_error")
        reader.SetSystemLengthUnit(1.0)
        roots = reader.NbRootsForTransfer()
        transferred = reader.TransferRoots()
        row.update(roots=roots, transferred=transferred)
        if not transferred or not reader.NbShapes():
            issues.append("no_shapes")
            return row
        if roots != transferred:
            issues.append("partial_transfer")
        shape = reader.OneShape()
        if shape.IsNull():
            issues.append("null_shape")
            return row

        def entities(kind):
            items = TopTools_IndexedMapOfShape()
            TopExp.MapShapes_s(shape, kind, items)
            return items

        solids = entities(TopAbs_SOLID)
        row.update(solids=solids.Extent(), shells=entities(TopAbs_SHELL).Extent(),
                   faces=entities(TopAbs_FACE).Extent(), edges=entities(TopAbs_EDGE).Extent())
        if not row["solids"]:
            issues.append("no_solid")
        shells = entities(TopAbs_SHELL)
        if any(not BRep_Tool.IsClosed_s(shells.FindKey(i))
               for i in range(1, shells.Extent() + 1)):
            issues.append("open_shell")
        if row["solids"] > 1:
            issues.append("multiple_solids")
        if any(TopExp_Explorer(shape, kind, TopAbs_SOLID).More()
               for kind in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX)):
            issues.append("geometry_outside_solids")
        row["valid"] = BRepCheck_Analyzer(shape, True).IsValid()
        if not row["valid"]:
            issues.append("invalid_brep")
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(shape, box, False, False)
        if box.IsVoid() or box.IsOpen():
            issues.append("unbounded_or_empty")
        else:
            coords = box.Get()
            for i, axis in enumerate("xyz"):
                row[axis + "_mm"] = coords[i + 3] - coords[i]
            if not all(math.isfinite(x) for x in coords):
                return dict(file=path.name, status="error", issues=["nonfinite_bounds"])
        if row["valid"] and row["faces"]:
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(shape, props, 1e-8, False)
            row["area_mm2"] = props.Mass()
            if not math.isfinite(row["area_mm2"]) or row["area_mm2"] <= 0:
                row.pop("area_mm2")
                issues.append("bad_area")
        if not issues:
            props = GProp_GProps()
            BRepGProp.VolumeProperties_s(solids.FindKey(1), props, 1e-8, True, False)
            volume = props.Mass()
            if math.isfinite(volume) and volume > 0:
                row["volume_mm3"] = volume
            else:
                issues.append("bad_volume")
        row["status"] = "review" if issues else "ok"
    except Exception as exc:
        issues.append(type(exc).__name__)
    return row


def scan(path):
    """Yield reports in stable order. Only identical bytes count as duplicates."""
    root = Path(path)
    paths = [root] if root.is_file() else sorted(
        p for p in root.rglob("*") if p.suffix.lower() in {".stp", ".step"}
        and not p.is_symlink() and p.is_file())
    seen = {}
    for item in paths:
        row = inspect_step(item)
        if root.is_dir():
            row["file"] = item.relative_to(root).as_posix()
        digest = row.get("sha256")
        if digest in seen:
            row["duplicate_of"] = seen[digest]
        elif digest:
            seen[digest] = row["file"]
        yield row
