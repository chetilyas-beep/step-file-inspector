"""One report per file, including transfer and validation failures."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys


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
        shells = entities(TopAbs_SHELL)
        row.update(solids=solids.Extent(), shells=shells.Extent(),
                   faces=entities(TopAbs_FACE).Extent(), edges=entities(TopAbs_EDGE).Extent())
        if not row["solids"]:
            issues.append("no_solid")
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
            spans = [coords[i + 3] - coords[i] for i in range(3)]
            if not all(math.isfinite(x) for x in spans):
                issues.append("nonfinite_bounds")
                return row
            row.update(zip(("x_mm", "y_mm", "z_mm"), spans))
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


def _failed(path, issue):
    return dict(file=path.name, status="error", issues=[issue])


def _isolated(path, timeout):
    # Use this copy of the module even in a source checkout. Keep the input
    # directory out of the worker's default import search path.
    try:
        proc = subprocess.run(
            [sys.executable, "-P", str(Path(__file__).resolve()), str(path)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return _failed(path, "reader_timeout")
    except OSError:
        return _failed(path, "worker_unavailable")
    if proc.returncode:
        return _failed(path, "worker_failed")
    try:
        row = json.loads(proc.stdout)
    except ValueError:
        return _failed(path, "worker_failed")
    if (not isinstance(row, dict) or row.get("file") != path.name
            or row.get("status") not in ("ok", "review", "error")
            or not isinstance(row.get("issues"), list)):
        return _failed(path, "worker_failed")
    return row


def _inspect(path, timeout, max_bytes):
    if max_bytes is not None:
        try:
            if path.stat().st_size > max_bytes:
                return _failed(path, "file_too_large")
        except OSError:
            return _failed(path, "stat_failed")
    if timeout is not None:
        return _isolated(path, timeout)
    return inspect_step(path)


def scan(path, *, timeout=None, max_bytes=None):
    """Yield reports in stable order. Only identical bytes count as duplicates.

    Set timeout in seconds to run each file in a fresh process. Set max_bytes
    to skip oversized inputs before hashing or importing them. Neither limit
    is enabled by default. Process isolation is not a security sandbox.
    """
    if timeout is not None and (isinstance(timeout, bool)
                                or not isinstance(timeout, (int, float))
                                or not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout must be a finite positive number of seconds")
    if max_bytes is not None and (type(max_bytes) is not int or max_bytes <= 0):
        raise ValueError("max_bytes must be a positive integer")
    root = Path(path)
    paths = [root] if root.is_file() else sorted(
        p for p in root.rglob("*") if p.suffix.lower() in {".stp", ".step"}
        and not p.is_symlink() and p.is_file())
    seen = {}
    for item in paths:
        row = _inspect(item, timeout, max_bytes)
        if root.is_dir():
            row["file"] = item.relative_to(root).as_posix()
        digest = row.get("sha256")
        if digest in seen:
            row["duplicate_of"] = seen[digest]
        elif digest:
            seen[digest] = row["file"]
        yield row


if __name__ == "__main__":
    # Private worker protocol. Reserve the original pipe for one JSON record.
    # Redirect native CAD diagnostics before importing any bindings.
    with os.fdopen(os.dup(1), "w", encoding="ascii") as result:
        os.dup2(2, 1)
        json.dump(inspect_step(sys.argv[1]), result, allow_nan=False)
