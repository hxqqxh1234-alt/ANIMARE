"""Check explicit, independently annotated part requirements before compilation.

Runs on layout + poses + an inventory from the drawing. A combined mesh can
render the exact neutral image and still fail this test. No role is guessed
from a layer name. Canvas anchors (including any padding) use screen sides.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

from .bundle import digest, local_file
from .model import read_json, require, validate, write_json


def changed_axes(forms, value):
    """Change one parameter while holding all other coordinates fixed."""
    for axis in forms[0]["key"]:
        seen = {}
        for form in forms:
            rest = tuple(sorted((k, v) for k, v in form["key"].items() if k != axis))
            data = form[value]
            if rest in seen and seen[rest] != data:
                yield axis
                break
            seen[rest] = data


def drivers(spec, *, include_opacity=True):
    """An axis with a row of identical keyforms does not move the part."""
    result = defaultdict(set)
    for ctl in spec["controls"]:
        prop = "angle" if ctl["kind"] == "rotation" else "offsets"
        active = set(changed_axes(ctl["forms"], prop))
        for name in ctl["layers"]:
            result[name].update(active)
    if include_opacity:
        for name, forms in spec["opacity"].items():
            result[name].update(changed_axes(forms, "opacity"))
    return result


def _shape(spec, name, alpha, x, y, rule):
    """Estimate change across an opaque grid. Ratios are review cues only."""
    import numpy as np
    from .attachment import design_shape
    require(set(rule) <= {"axes", "reviewStretch", "reviewBend"} and rule.get("axes")
            and len(rule["axes"]) <= 3 and len(set(rule["axes"])) == len(rule["axes"])
            and set(rule["axes"]) <= spec["parameters"].keys(), "invalid shape axes")
    for key, low in (("reviewStretch", 1), ("reviewBend", 0)):
        if key in rule:
            require(math.isfinite(rule[key]) and rule[key] >= low, "invalid shape review limit")
    step = max(1, math.ceil(max(alpha.size)/24))
    j, i = np.where(np.asarray(alpha)[::step, ::step] >= 230)
    points = np.column_stack([x+i*step+.5, y+j*step+.5])
    review = []
    result = dict(step=step, count=len(points), review=review)
    if len(points) < 6 or np.linalg.matrix_rank(points-points.mean(0)) < 2:
        review.append("insufficient opaque material points")
        return result
    try:
        rows = design_shape(spec, name, points, rule["axes"])
    except ValueError as exc:
        review.append("design shape unavailable: " + str(exc))
        return result
    result["samples"] = rows
    if any(r["reflected"] or r["anisotropy"] is None for r in rows):
        review.append("projected shape reflected or collapsed")
    if any((r["anisotropy"] or 0) > rule.get("reviewStretch", math.inf) for r in rows):
        review.append("check foreshortening or stretch")
    if any(r["affineFraction"] > rule.get("reviewBend", math.inf) for r in rows):
        review.append("check local bending")
    return result


def _mask(root, entry, size):
    from PIL import Image
    path = local_file(root, entry["path"])
    require(digest(path) == entry["sha256"], f"mask fingerprint mismatch: {path.name}")
    x, y = entry["origin"]
    with Image.open(path) as im:
        require(im.mode == "L" and im.getbbox() and type(x) is int and type(y) is int
                and x >= 0 and y >= 0 and x+im.width <= size[0] and y+im.height <= size[1],
                f"empty, misaligned or non-grey mask: {path.name}")
        return im.copy(), x, y


def save_regions(folder, masks):
    """Store tight lossless evidence with canvas origins and fingerprints.

    masks[layer][purpose] = (uint8 mask, (left, top)). The folder must be
    new. Opaque support and the intended footprint must be recorded separately.
    """
    import numpy as np
    from PIL import Image
    folder = Path(folder)
    require(masks, "empty mask set")
    folder.mkdir()
    records = {}
    index = 0
    for layer, items in masks.items():
        require(items and isinstance(layer, str) and layer, "invalid layer or empty masks")
        entries = records[layer] = {}
        for key, (mask, origin) in items.items():
            data = np.asarray(mask)
            require(isinstance(key, str) and key and data.ndim == 2 and data.dtype == np.uint8
                    and data.any() and len(origin) == 2 and all(type(i) is int for i in origin),
                    "invalid mask or origin")
            im = Image.fromarray(data)
            bounds = im.getbbox()
            offset = [a+b for a, b in zip(origin, bounds[:2])]
            require(min(offset) >= 0, "mask extends outside the canvas")
            index += 1
            path = folder/f"{index:03d}.png"
            im.crop(bounds).save(path)
            entries[key] = dict(path=path.name, origin=offset, sha256=digest(path))
    write_json(folder/"regions.json", records, pretty=True)
    return folder/"regions.json"


def _exposure(rule, root, parts, roles, masks, size, name, folder, index):
    """Inspect intended material, including holes missing from the base tile."""
    from PIL import Image
    import numpy as np
    from .underpaint import reveal_zone
    require(set(rule) <= {"target", "box", "covers", "guard", "seam", "proof", "smooth", "footprint"},
            "unknown exposure rule")
    l, t, r, b = rule["box"]
    require(all(type(i) is int for i in (l, t, r, b)) and 0 <= l < r <= size[0]
            and 0 <= t < b <= size[1], f"invalid exposure box: {name}")
    base = roles[rule.get("target", name)]["layer"]
    covers = {roles[k]["layer"]: bounds for k, bounds in rule["covers"].items()}
    require(covers and base not in covers and len(covers) == len(rule["covers"]),
            "empty or ambiguous exposure")
    require(all(len(v) == 4 and all(type(i) is int for i in v)
                and v[0] <= 0 <= v[1] and v[2] <= 0 <= v[3] for v in covers.values())
            and all(type(rule.get(k, 0)) is int and 0 <= rule.get(k, 0) <= max(size)
                    for k in ("guard", "seam")), "invalid occluder bounds or margins")
    # Include context on every side. Cropping first would create false holes
    # even when a thick stationary overhang extends outside the requested box.
    guard, seam = rule.get("guard", 0), rule.get("seam", 0)
    pad = min(max(size), max(abs(i) for limits in covers.values() for i in limits) + guard + seam)
    left, top = max(l-pad, 0), max(t-pad, 0)
    right, bottom = min(r+pad, size[0]), min(b+pad, size[1])
    crop = (l-left, t-top, r-left, b-top)
    def tile(key):
        part = parts[key]
        x, y = part["rect"]["left"], part["rect"]["top"]
        with Image.open(local_file(root, part["image"]["path"])) as im:
            return im.crop((left-x, top-y, right-x, bottom-y))
    backing = tile(base).crop(crop)
    foreground = Image.new("RGBA", backing.size)
    a = []
    for key in parts:
        if key in covers:
            front = tile(key)
            foreground.alpha_composite(front.crop(crop))
            a.append((np.asarray(front.getchannel("A")), covers[key]))
    if "footprint" in rule:
        image, x, y = masks[(base, rule["footprint"])]
        want = np.asarray(image.crop((left-x, top-y, right-x, bottom-y)))
        require(want[t-top:b-top, l-left:r-left].max() >= 128, "footprint misses exposure")
    else:
        want = np.full((bottom-top, right-left), 255, np.uint8)
    nominal = reveal_zone(want, a, guard=guard)[t-top:b-top, l-left:r-left]
    zone = reveal_zone(want, a, guard=guard, seam=seam)[t-top:b-top, l-left:r-left] if seam else nominal
    needed = zone >= 128
    alpha = np.asarray(backing.getchannel("A"))
    missing = needed & (alpha < 200)
    unknown = None
    if rule.get("proof"):
        done = np.zeros(needed.shape, bool)
        for key in rule["proof"]:
            if (base, key) in masks:
                image, x, y = masks[(base, key)]
                done |= np.asarray(image.crop((l-x, t-y, r-x, b-y))) >= 128
        unknown = needed & ~done
    data = dict(box=rule["box"], layer=base, pixels=int(needed.sum()), holes=int(missing.sum()),
                seamPixels=int((needed & (nominal<128)).sum()), seamHoles=int((missing & (nominal<128)).sum()),
                unaccounted=int(unknown.sum()) if unknown is not None else None, review=[])
    if not data["pixels"]:
        data["review"].append("no exposure in this box")
    elif unknown is None:
        data["review"].append("no repair evidence specified")
    if "smooth" in rule:
        from .fidelity import surface_noise
        smooth = rule["smooth"]
        require(set(smooth) == {"radius", "reviewAbove"} and
                all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in smooth.values())
                and smooth["radius"] <= max(backing.size), "invalid surface limits")
        # Use only opaque, newly exposed material. Surface noise excludes
        # neighbours outside the region and thin borders at the chosen scale.
        try:
            score = surface_noise(np.asarray(backing.convert("RGB")), (nominal >= 220) & (alpha >= 245),
                                  smooth["radius"])
        except ValueError:
            score = None
            data["review"].append("insufficient smooth interior")
        if score and score["rms"] > smooth["reviewAbove"]:
            data["review"].append("surface texture above reference")
        data["smooth"] = dict(limits=smooth, result=score)
    if folder is not None:
        prefix = f"{index:02d}"
        plate = Image.new("RGBA", backing.size, "#433b4d")
        plate.alpha_composite(backing)
        overlay = plate.copy()
        overlay.alpha_composite(foreground)
        diagnostic = np.array(plate)
        diagnostic[needed, :3] = [40, 178, 162] if unknown is not None else [145, 142, 193]
        if unknown is not None:
            diagnostic[unknown, :3] = [247, 175, 68]
        diagnostic[missing, :3] = [227, 55, 85]
        strip = Image.new("RGB", (3*backing.width, backing.height))
        for k, im in enumerate((overlay, plate, Image.fromarray(diagnostic))):
            strip.paste(im, (k*backing.width, 0))
        data.update(sheet=prefix+".png", mask=prefix+"-zone.png")
        strip.save(folder/data["sheet"])
        Image.fromarray(zone).save(folder/data["mask"])
        if seam:
            data["nominalMask"] = prefix+"-nominal.png"
            Image.fromarray(nominal).save(folder/data["nominalMask"])
    return data


def audit(layout_path, poses_path, plan, *, regions=None, sheets=None):
    """Return all violated requirements. Corrupt files or invalid plans raise."""
    from PIL import Image
    layout_path, poses_path = Path(layout_path), Path(poses_path)
    layout, spec = read_json(layout_path), read_json(poses_path)
    validate(spec, layout)
    parts = {t["name"]: t for t in layout["layers"]}
    size = tuple(layout["canvas"][d] for d in ("width", "height"))
    active = drivers(spec)
    movement = drivers(spec, include_opacity=False)
    positions = {key: pos for pos, key in enumerate(parts)}
    roles = plan["roles"]
    require(plan["schema"] == 1 and isinstance(roles, dict) and roles, "expected a nonempty role inventory")
    require(set(plan) <= {"schema", "canvas", "roles", "notes", "exposures"}, "unknown inventory key")
    require(tuple(plan["canvas"]) == size, "inventory and layout coordinates differ")
    masks = read_json(regions) if regions else {}
    failures, evidence, owners, review = [], {}, {}, []
    verified = {}
    folder = Path(sheets) if sheets is not None else None
    if folder is not None:
        folder.mkdir()

    def issue(role, reason):
        failures.append({"role": role, "reason": reason})

    for role, rule in roles.items():
        allowed = {"layer", "mustMove", "mustIgnore", "above", "clip", "probes", "area", "masks", "shape"}
        require(role and set(rule) <= allowed, f"unknown rule for {role}")
        name = rule["layer"]
        require(isinstance(name, str) and name, f"invalid primary layer for {role}")
        if name in owners:
            issue(role, f"combined with {owners[name]} on {name}")
        owners[name] = role
        needed, blocked = set(rule.get("mustMove", [])), set(rule.get("mustIgnore", []))
        require(not needed & blocked, f"conflicting drivers for {role}")
        require((needed | blocked) <= spec["parameters"].keys(), f"unknown driver for {role}")
        if name not in parts:
            issue(role, f"missing layer {name}")
            continue
        if needed - movement[name]:
            issue(role, f"missing motion {sorted(needed-movement[name])}")
        if active[name] & blocked:
            issue(role, f"unexpected motion {sorted(active[name] & blocked)}")
        for below in rule.get("above", []):
            if below not in positions or positions[name] <= positions[below]:
                issue(role, f"{name} must sit above {below}")
        if "clip" in rule and spec["clips"].get(name) != rule["clip"]:
            issue(role, f"expected clip {rule['clip']}")
        part = parts[name]
        path = local_file(layout_path.parent, part["image"]["path"])
        rect = part["rect"]
        x, y = rect["left"], rect["top"]
        with Image.open(path) as im:
            require(im.mode == "RGBA" and im.size == (rect["width"], rect["height"]),
                    f"{name}: expected an RGBA tile matching the layout")
            alpha = im.getchannel("A")
        mass = sum(i*n for i, n in enumerate(alpha.histogram())) / 255
        if mass == 0:
            issue(role, f"empty tile {name}")
        if "area" in rule:
            low, high = rule["area"]
            require(0 < low <= high, f"invalid opaque area limits for {role}")
            if not low <= mass <= high:
                issue(role, f"alpha area {mass:.1f} outside {low}..{high}")
        readings = []
        for px, py, low, high in rule.get("probes", []):
            require(all(type(k) is int for k in (px, py, low, high))
                    and 0 <= px < size[0] and 0 <= py < size[1] and 0 <= low <= high <= 255,
                    f"invalid probe for {role}")
            opacity = (alpha.getpixel((px-x, py-y))
                       if 0 <= px-x < alpha.width and 0 <= py-y < alpha.height else 0)
            readings.append(opacity)
            if not low <= opacity <= high:
                issue(role, f"alpha {opacity} at ({px},{py}), expected {low}..{high}")
        used = {}
        for key in rule.get("masks", []):
            entry = masks.get(name, {}).get(key)
            if not entry:
                issue(role, f"missing mask {name}/{key}")
                continue
            mask, ox, oy = _mask(Path(regions).parent, entry, size)
            verified[name, key] = mask, ox, oy
            # Evidence must at least overlap the named part. A clipped
            # shadow may extend beyond the coverage of the underlying tile.
            from PIL import ImageChops
            crop = alpha.crop((ox-x, oy-y, ox-x+mask.width, oy-y+mask.height))
            overlap = ImageChops.multiply(crop, mask)
            if not overlap.getbbox():
                issue(role, f"mask misses layer {name}/{key}")
            used[key] = entry["sha256"]
        evidence[role] = dict(layer=name, sha256=digest(path), area=round(mass, 3),
                              alpha=readings, drivers=sorted(active[name]), movement=sorted(movement[name]), masks=used)
        if "shape" in rule:
            shape = _shape(spec, name, alpha, x, y, rule["shape"])
            evidence[role]["shape"] = shape
            review.extend(dict(role=role, reason=reason) for reason in shape["review"])
    exposures = {}
    for index, (name, rule) in enumerate(plan.get("exposures", {}).items(), 1):
        role = rule.get("target", name)
        require(role in roles and set(rule["covers"]) <= roles.keys(), "exposure references unknown role")
        proof = set(rule.get("proof", []))
        foot = rule.get("footprint")
        require(proof <= set(roles[role].get("masks", [])), f"undeclared proof mask for {role}")
        if "footprint" in rule:
            require(foot in roles[role].get("masks", []) and foot not in proof,
                    "use a separate intended footprint")
        if role not in evidence or not set(rule["covers"]) <= evidence.keys():
            issue(name, "cannot test exposure with missing layers")
            continue
        base = roles[role]["layer"]
        if foot and (base, foot) not in verified:
            issue(name, "cannot test exposure with missing footprint")
            continue
        if any(positions[roles[k]["layer"]] <= positions[base] for k in rule["covers"]):
            issue(name, "occluder not in front of target")
            continue
        if len({roles[k]["layer"] for k in rule["covers"]}) < len(rule["covers"]):
            issue(name, "merged occluders cannot be tested independently")
            continue
        row = _exposure(rule, layout_path.parent, parts, roles, verified, size, name, folder, index)
        exposures[name] = row
        review.extend(dict(role=name, reason=reason) for reason in row["review"])
        if row["holes"] or row["unaccounted"]:
            reason = f"exposed material: {row['holes']} holes"
            if row["unaccounted"] is not None:
                reason += f", {row['unaccounted']} without evidence"
            issue(name, reason)
    return dict(layout=digest(layout_path), poses=digest(poses_path), exposures=exposures,
                regions=digest(regions) if regions else None, roles=evidence,
                issues=failures, review=review, passed=not failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("layout", "poses", "plan"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--regions", type=Path)
    parser.add_argument("--sheets", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.report:
        require(not args.report.exists(), "use a new report path")
    data = audit(args.layout, args.poses, read_json(args.plan), regions=args.regions, sheets=args.sheets)
    data["plan"] = digest(args.plan)
    if args.report:
        require(not args.report.exists(), "use a new report path")
        write_json(args.report, data, pretty=True)
    print(json.dumps({"checked": len(data["roles"]), "issues": data["issues"], "review": data["review"]},
                     ensure_ascii=False))
    return 0 if data["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
