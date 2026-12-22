"""Map validated design inputs to a fresh PSD2Live project through its published MCP tools."""
from __future__ import annotations

import itertools
import math
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .bundle import _layers, digest, local_file
from .editor import editor
from .model import positions, read_json, require, write_json


def _pieces(rows, limit):
    stream = iter(rows)
    while batch := list(itertools.islice(stream, limit)):
        yield batch


def _import(work, source, layout, name, temp):
    # In this editor the source filename determines the exported basename.
    # Work from a disposable copy instead of renaming the user's layout.
    layers = []
    for n, layer in enumerate(layout["layers"]):
        image = layer["image"]
        raster = f"tile{n:04d}.png"
        copyfile(local_file(source.parent, image["path"]), temp/raster)
        # Keep the editor's name-based face presets from injecting a second
        # blink driver. Restore authored names after geometry generation.
        layers.append(dict(layer, name=f"Sheet{n:04d}", tags=[], image=dict(image, path=raster)))
    path = temp/(name + ".json")
    write_json(path, dict(layout, name=name, layers=layers))
    work.edit("project_import_layout", path=str(path))


def _structure(plan, existing, meshes):
    params = plan["parameters"]
    for key, row in params.items():
        command = "parameter_update" if key in existing else "parameter_create"
        yield command, dict(parameter_id=key, name=row["name"], min=row["min"],
                            max=row["max"], default=row["default"])
    for key in sorted(existing - params.keys()):
        yield "parameter_delete", dict(parameter_id=key)

    labels = [dict(action="rename", kind="mesh", id=mesh, name=label)
              for label, mesh in meshes.items()]
    for edits in _pieces(labels, 100):
        yield "rig_edit_structure", dict(edits=edits)
    masks = [dict(action="static", kind="mesh", id=meshes[layer], masked_by=[meshes[mask]])
             for layer, mask in plan["clips"].items()]
    for edits in _pieces(masks, 100):
        yield "rig_edit_structure", dict(edits=edits)

    scale = plan["scale"]
    parent = dict.fromkeys(meshes)
    for ctrl in plan["controls"]:
        # The editor expects a child's rest rectangle in its parent's local
        # coordinates. Only the outermost cage is measured in canvas pixels.
        ancestor = parent[ctrl["layers"][0]]
        parent.update(dict.fromkeys(ctrl["layers"], ctrl))
        common = dict(id=ctrl["id"], name=ctrl["id"], add_to="parent_of_selected",
                      meshes=[meshes[layer] for layer in ctrl["layers"]])
        if ctrl["kind"] == "warp":
            x, y, w, h = ctrl["rect"]
            if ancestor is None:
                x, y, w, h = (v*scale for v in ctrl["rect"])
            elif ancestor["kind"] == "warp":
                ax, ay, aw, ah = ancestor["rect"]
                x, y, w, h = (x-ax)/aw, (y-ay)/ah, w/aw, h/ah
            else:
                raise ValueError("warp below rotation is not supported by this adapter")
            yield "canvas_warp", dict(common, rows=ctrl["rows"], columns=ctrl["cols"],
                                      bounds=dict(x=x, y=y, w=w, h=h))
        else:
            yield "canvas_rotation", dict(common, origin=[v*scale for v in ctrl["pivot"]])


def _offsets(ctrl):
    """Each change normalizes translation to the bounds at its start.

    A key can require more than 16 independent operations. Changes later in
    that key see the new envelope. Track it in design units and convert once
    per batch, otherwise an earlier boundary displacement rescales the rest.
    """
    rest = positions(ctrl["rect"], ctrl["cols"], ctrl["rows"])
    for form in ctrl["forms"]:
        groups = {}
        for index, (u, v) in enumerate(form["offsets"]):
            if u or v:
                groups.setdefault((u, v), []).append(index)
        current = rest.copy()
        for part in _pieces(groups.items(), 16):
            xs, ys = zip(*current)
            width, height = max(xs)-min(xs), max(ys)-min(ys)
            require(width > 0 and height > 0, "collapsed intermediate cage: " + ctrl["id"])
            operations = []
            for (dx, dy), indices in part:
                operations.append(dict(type="translate", delta=(dx/width, dy/height),
                                       selection=dict(indices=indices)))
                for index in indices:
                    x, y = rest[index]
                    current[index] = (x+dx, y+dy)
            yield dict(target="warp:" + ctrl["id"], key=form["key"], operations=operations)


def _poses(plan, meshes):
    # Seed all positions in a control before moving any point. Otherwise the
    # editor can interpolate an already edited key into the next new key.
    for ctrl in plan["controls"]:
        target = ctrl["kind"] + ":" + ctrl["id"]
        keys = [dict(target=target, key=f["key"], op="seed") for f in ctrl["forms"]]
        for changes in _pieces(keys, 100):
            yield "keyform_apply", dict(changes=changes)
        if ctrl["kind"] == "warp":
            for changes in _pieces(_offsets(ctrl), 48):
                yield "rig_deform", dict(changes=changes)
        else:
            changes = (dict(target=target, key=f["key"], op="set", geometry={"angle": f["angle"]})
                       for f in ctrl["forms"])
            for group in _pieces(changes, 100):
                yield "keyform_apply", dict(changes=group)

    opacity = [dict(op="set", target="mesh:" + meshes[name], key=row["key"],
                    channels={"opacity": row["opacity"]})
               for name, track in plan["opacity"].items() for row in track]
    for changes in _pieces(opacity, 100):
        yield "keyform_apply", dict(changes=changes)
    for row in plan["physics"]:
        yield "physics_put", row
    for expression in plan["expressions"]:
        yield "expression_put", dict(expression=expression)


def pin_atlas(work, tiles):
    """Changing one tile may repack others. Never accept pins without a final read."""
    history = []
    if not tiles:
        return history
    for i in range(3):
        rows = {r["layer_id"]: r for r in work.query("atlas_get")["tiles"]}
        require(rows.keys() == tiles.keys(), "atlas readback incomplete")
        wrong = [k for k, target in tiles.items()
                 if any(rows[k][axis] != v for axis, v in target.items())
                 or rows[k].get("rotation", 0) != 0 or rows[k].get("scale", 1) != 1]
        history.append(wrong)
        if not wrong:
            return history
        if i < 2:
            work.apply("Set atlas placement", (("atlas_set_tile", dict(layer_id=k, pin=tiles[k]))
                                               for k in wrong))
    raise ValueError("atlas did not converge")


def _evidence(work, plan, inspections):
    params = work.inspect("parameters")
    require({p["id"] for p in params} == plan["parameters"].keys(), "parameter IDs changed")
    for row in params:
        expected = plan["parameters"][row["id"]]
        require(all(math.isclose(row[k], expected[k], abs_tol=1e-6, rel_tol=1e-6)
                    for k in ("min", "max", "default")), f"parameter drift: {row['id']}")
    objects = work.inspect("objects")
    indexed = {obj["target"] for obj in objects}
    for ctrl in plan["controls"]:
        require(ctrl["kind"] + ":" + ctrl["id"] in indexed, "missing control: " + ctrl["id"])
    physics = work.query("workspace_inspect", scope="physics")["groups"]
    require(len(physics) == len(plan["physics"]), "physics group count changed")
    return dict(validation=inspections, objects=objects, parameters=params, physics=physics)


def compile_project(exe, art, poses, out, *, tiles=None):
    art, poses, out = Path(art).resolve(strict=True), Path(poses).resolve(strict=True), Path(out).resolve()
    plan = read_json(poses)
    layout = read_json(art)
    _, checks = _layers(art, plan, tiles)
    out.mkdir(parents=True, exist_ok=False)
    name = plan["name"]
    project = out/(name + ".psd2live")
    # In 3.6.7 mesh-only export suppresses expressions. Changing this
    # *after* authoring can regenerate parameters, so decide before rig_generate.
    settings = {
        "texturePadding": 8, **plan.get("settings", {}),
        "meshOnly": not (plan["expressions"] or plan["physics"]),
        "generateDeformers": False, "seeThroughBrows": False, "seeThroughEyes": False,
        "mouthOutlineEnabled": False,
        # Allow explicit physics and expressions, suppress the editor's
        # automatic secondary motion and default animation tracks.
        "generatePhysics": True, "physicsFrontHair": False, "physicsBackHair": False,
        "physicsEyeJelly": False, "exportMotions": True, "motionBasic": False,
        "motionIdle": False, "motionNod": False, "motionBlink": False,
        "motionShake": False, "motionSkeleton": False,
    }
    with TemporaryDirectory(dir=out) as folder, editor(exe) as work:
        _import(work, art, layout, name, Path(folder))
        work.edit("settings_update", changes=settings)
        work.edit("rig_generate")
        objects = work.inspect("objects")
        by_layer = {obj["layerId"]: obj["target"].split(":", 1)[1]
                    for obj in objects if obj["target"].startswith("mesh:")}
        require(set(by_layer) == {l["id"] for l in layout["layers"]}, "mesh coverage changed")
        meshes = {l["name"]: by_layer[l["id"]] for l in layout["layers"]}
        defaults = {p["id"] for p in work.inspect("parameters")}
        work.apply("Bind layers", _structure(plan, defaults, meshes))
        work.apply("Set keyforms", _poses(plan, meshes))
        checks["atlas_drift"] = pin_atlas(work, tiles)
        record = _evidence(work, plan, checks)
        work.edit("project_save_as", path=str(project))
    checks["source_sha256"] = digest(project)
    write_json(out/"authoring.json", record, pretty=True)
    return project


def export(exe, project, base, target):
    project = Path(project).resolve(strict=True)
    base = Path(base).resolve()
    require(not base.exists() and target in {"vtube-studio", "cmo3"}, "invalid export destination")
    with editor(exe) as work:
        work.edit("project_open", path=str(project))
        work.edit("project_export_target", target=target, output_directory=str(base))
    report = local_file(base, f"{project.stem}.{target}.report.json")
    dest = base.parent/report.name
    require(not dest.exists(), "existing export report")
    report.rename(dest)
    return dest
