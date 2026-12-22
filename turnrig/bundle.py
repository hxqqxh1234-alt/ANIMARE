"""Portable, data-only inputs at the boundary between rig design and compilation."""
from __future__ import annotations

from hashlib import sha256
import math
from pathlib import Path, PureWindowsPath
from shutil import copyfile

from .model import read_json, require, validate, write_json


def digest(path):
    h = sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def local_file(root, name):
    """Only portable, non-aliased relative paths can be reproduced on Windows."""
    require(isinstance(name, str) and name and not any(c in name for c in '\\:*?"<>|')
            and all(ord(c) >= 32 for c in name) and all(
                part and not part.endswith((" ", ".")) and not PureWindowsPath(part).is_reserved()
                for part in name.split("/")), f"invalid relative path: {name!r}")
    root = Path(root).resolve(strict=True)
    path = root / name
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_size > 0,
            f"expected a non-empty local file: {name}")
    return path


def _check_tiles(layout, spec, tiles):
    if tiles is None:
        return
    settings = spec.get("settings", {})
    size, pad = settings.get("atlasSize", 4096), settings.get("texturePadding", 8)
    require(isinstance(tiles, dict) and tiles.keys() == {p["id"] for p in layout["layers"]},
            "atlas must cover exactly the source layer IDs")
    occupied = []
    for layer in layout["layers"]:
        key = layer["id"]
        tile = tiles[key]
        require(isinstance(tile, dict) and tile.keys() == {"page", "x", "y"}
                and all(type(v) is int and v >= 0 for v in tile.values()), "bad atlas pin: " + key)
        page, x, y = tile["page"], tile["x"], tile["y"]
        left, top = x - pad, y - pad
        right, bottom = x + layer["image"]["width"] + pad, y + layer["image"]["height"] + pad
        require(min(left, top) >= 0 and max(right, bottom) <= size, "outside atlas: " + key)
        for other, i, l, t, r, b in occupied:
            require(page != i or left >= r or right <= l or top >= b or bottom <= t,
                    f"atlas overlap: {other} and {key}")
        occupied.append((key, page, left, top, right, bottom))


def _layers(layout_path, spec, tiles):
    from PIL import Image
    layout = read_json(layout_path)
    checks = validate(spec, layout)
    require(not PureWindowsPath(spec["name"]).is_reserved(), "reserved project name")
    require(all(type(layout["canvas"][k]) is int and layout["canvas"][k] > 0
                for k in ("width", "height")), "invalid canvas size")
    files = {"layers/layout.json": layout_path}
    ids = set()
    for layer in layout["layers"]:
        key, info, rect = layer["id"], layer["image"], layer["rect"]
        require(isinstance(key, str) and key and key not in ids, f"bad or repeated layer ID: {key}")
        ids.add(key)
        name = info["path"]
        path = local_file(layout_path.parent, name)
        require(path.suffix.lower() == ".png", "expected a PNG layer: " + name)
        require(all(type(rect[k]) is int for k in ("left", "top", "width", "height")),
                "expected integer layer coordinates: " + key)
        with Image.open(path, formats=["PNG"]) as image:
            require(image.size == (rect["width"], rect["height"]) == (info["width"], info["height"]),
                    f"raster dimensions disagree: {key} ({name})")
            image.verify()
        files["layers/" + name] = path
    _check_tiles(layout, spec, tiles)
    return files, checks


def _extras(spec, motions, directory, profile):
    files = {}
    require(isinstance(motions, dict), "expected motion groups")
    for group, rows in motions.items():
        require(group and isinstance(rows, list) and rows, f"empty motion group: {group}")
        for row in rows:
            name = row["File"]
            path = local_file(directory, name)
            require(name.endswith(".motion3.json") and not row.get("Sound"),
                    f"expected a standalone motion3 file: {name}")
            motion = read_json(path)
            require(motion["Version"] == 3 and all(
                c["Target"] != "Parameter" or c["Id"] in spec["parameters"] for c in motion["Curves"]),
                "motion references an unknown parameter: " + name)
            files[name] = path
    if profile is not None:
        cfg = read_json(profile)
        refs = cfg["FileReferences"]
        require(cfg["Version"] == 1 and refs["Model"] == spec["name"] + ".model3.json",
                "VTS profile targets a different model")
        for row in cfg["ParameterSettings"]:
            pid = row["OutputLive2D"]
            require(pid in spec["parameters"], "unknown VTS parameter: " + pid)
            require(all(type(row[k]) in (int, float) and math.isfinite(row[k]) for k in
                        ("InputRangeLower", "InputRangeUpper", "OutputRangeLower", "OutputRangeUpper")),
                    "bad VTS range: " + pid)
        for field in ("IdleAnimation", "IdleAnimationWhenTrackingLost"):
            require(not refs.get(field) or refs[field] in files, "unlisted VTS motion: " + field)
        expressions = {f'{spec["name"]}.{exp["id"]}.exp3.json' for exp in spec["expressions"]}
        for hotkey in cfg["Hotkeys"]:
            name = hotkey.get("File")
            if name:
                targets = expressions if hotkey["Action"] == "ToggleExpression" else files
                require(name in targets, "unlisted VTS hotkey target: " + name)
        if icon := refs.get("Icon"):
            path = local_file(profile.parent, icon)
            require(path.suffix.lower() in (".png", ".jpg", ".jpeg"), "invalid icon type")
            files[icon] = path
        files[spec["name"] + ".vtube.json"] = profile
    return {"extras/" + k:v for k,v in files.items()}


def freeze(layout, poses, out, *, placement=None, motions=None, profile=None, bleed=False):
    """Capture only the referenced inputs, never a model, texture atlas or project."""
    layout, poses, out = Path(layout).resolve(strict=True), Path(poses).resolve(strict=True), Path(out)
    spec = read_json(poses)
    atlas = read_json(placement) if placement else None
    tiles = atlas["tiles"] if atlas is not None else None
    groups = read_json(motions) if motions else {}
    if "FileReferences" in groups:
        groups = groups["FileReferences"].get("Motions", {})
    files, _ = _layers(layout, spec, tiles)
    files["poses.json"] = poses
    files.update(_extras(spec, groups, Path(motions).parent if motions else None,
                         Path(profile) if profile else None))
    require(len({p.casefold() for p in files}) == len(files), "file names collide on Windows")
    out.mkdir(parents=True, exist_ok=False)
    for name, src in files.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        copyfile(src, target)
    write_json(out/"recipe.json", dict(tiles=tiles, motions=groups, profile=bool(profile), bleed=bleed),
               pretty=True)
    hashes = {name:digest(src) for name,src in sorted(files.items())}
    hashes["recipe.json"] = digest(out/"recipe.json")
    write_json(out/"bundle.json", dict(format="turnrig-input", version=1, files=hashes), pretty=True)
    return verify(out)["summary"]


def verify(root):
    root = Path(root).resolve(strict=True)
    manifest = local_file(root, "bundle.json")
    bundle = read_json(manifest)
    require(bundle["format"] == "turnrig-input" and bundle["version"] == 1, "unknown input format")
    hashes = bundle["files"]
    actual = {f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()}
    expected_files = set(hashes) | {"bundle.json"}
    require(actual == expected_files, f"unexpected/missing files: {sorted(actual ^ expected_files)}")
    for name, expected in hashes.items():
        require(digest(local_file(root, name)) == expected, "input hash mismatch: " + name)
    spec = read_json(root/"poses.json")
    recipe = read_json(root/"recipe.json")
    require(recipe.keys() == {"tiles", "motions", "profile", "bleed"} and
            all(type(recipe[k]) is bool for k in ("profile", "bleed")), "unknown recipe")
    files, checks = _layers(root/"layers/layout.json", spec, recipe["tiles"])
    profile = root/"extras"/(spec["name"] + ".vtube.json") if recipe["profile"] else None
    files.update(_extras(spec, recipe["motions"], root/"extras", profile))
    require(set(files) | {"poses.json", "recipe.json"} == set(hashes), "unreferenced bundle content")
    counts = {k:v for k,v in checks.items() if isinstance(v, int)}
    summary = dict(name=spec["name"], files=len(hashes), sha256=digest(manifest), **counts)
    return dict(spec=spec, recipe=recipe, summary=summary, hashes=hashes)
