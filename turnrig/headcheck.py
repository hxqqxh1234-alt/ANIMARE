"""Delivery check for a frontal, layered portrait with two visible attached ears.

Verify the real bundle and build, then audit *design* geometry. The estimates
below compose bilinear warp fields. They are neither a Cubism evaluator nor
a visibility test. No generated files or project-specific code are imported.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from .bundle import digest, local_file
from .jointcheck import AX, AY, weights
from .model import read_json, require
from .rebuild import verify_build


def outline(layer, folder, scale):
    """One contiguous opaque span per row, in design units, ignoring transparent padding."""
    with Image.open(local_file(folder, layer["image"]["path"])) as image:
        mask = np.asarray(image.convert("RGBA"))[:, :, 3] >= 192
    rect = layer["rect"]
    rows = []
    for row in np.flatnonzero(mask.any(axis=1)):
        # A detached dot or highlight must not bridge a gap.
        edges = np.flatnonzero(np.diff(np.r_[False, mask[row], False])).reshape(-1, 2)
        left, right = edges[np.argmax(edges[:, 1] - edges[:, 0])]
        rows.append((row + rect["top"] + .5, left + rect["left"] + .5, right + rect["left"] - .5))
    require(len(rows) >= 8, "insufficient opaque rows in " + layer["name"])
    return np.asarray(rows) / scale


def interpolate(forms, field, params, inputs):
    """Evaluate the requested axes only, with all unrelated parameters at rest."""
    keep = [f for f in forms if all(k in inputs or v == params[k]["default"]
                                    for k, v in f["key"].items())]
    n = len(next(iter(inputs.values())))
    coeff = np.ones((n, len(keep)))
    for key, values in inputs.items():
        if key in keep[0]["key"]:
            axis, indices = np.unique([f["key"][key] for f in keep], return_inverse=True)
            if len(axis) > 1:
                coeff *= weights(axis, values)[:, indices]
    data = np.asarray([f[field] for f in keep], dtype=float)
    require(np.allclose(coeff.sum(axis=1), 1) and np.isfinite(data).all(), "invalid interpolation")
    return (coeff @ data.reshape(len(keep), -1)).reshape(n, *data.shape[1:])


def warp(points, control, deltas):
    cols, rows = control["cols"], control["rows"]
    x, y, w, h = control["rect"]
    uv = (points - [x, y]) * [cols / w, rows / h]
    require(np.all(uv >= -1e-6) and np.all(uv <= [cols + 1e-6, rows + 1e-6]),
            "probe outside warp domain: " + control["id"])
    ij = np.clip(uv.astype(int), 0, [cols - 1, rows - 1])
    index = ij[:, :, 0] + ij[:, :, 1] * (cols + 1)
    u, v = np.moveaxis(uv - ij, -1, 0)[..., None]
    sample = np.arange(len(points))[:, None]
    def line(i):
        return (1 - u) * deltas[sample, i] + u * deltas[sample, i + 1]
    return points + (1 - v) * line(index) + v * line(index + cols + 1)


def field(spec, inputs, names):
    """Children act first. Keep a single field for layers that share a parent."""
    params = spec["parameters"]
    paths = {k: [] for k in names}
    for c in reversed(spec["controls"]):
        affected = paths.keys() & set(c["layers"])
        if not affected:
            continue
        rotation = c["kind"] == "rotation"
        delta = interpolate(c["forms"], "angle" if rotation else "offsets", params, inputs)
        if not np.any(delta):
            continue
        require(not rotation, "active rotation at head probe: " + c["id"])
        for name in affected:
            paths[name].append((c, delta))
    def project(name, points):
        value = np.broadcast_to(np.asarray(points, float), (len(next(iter(inputs.values()))), len(points), 2))
        for c, delta in paths[name]:
            value = warp(value, c, delta)
        require(np.isfinite(value).all(), "non-finite probe: " + name)
        return value
    return project


def centres(rows, fractions):
    y, lo, hi = rows.T
    ys = y[0] + np.array(fractions) * (y[-1] - y[0])
    return np.column_stack((np.interp(ys, y, (lo + hi) / 2), ys))


def neck_band(face, neck, interval):
    """The throat may be drawn on the torso. Never divide by the shoulder width."""
    y, lo, hi = neck.T
    fy, fl, fr = face.T
    under = ((y >= (fy[0] + fy[-1]) / 2) & (y <= fy[-1]) &
             (hi > np.interp(y, fy, fl)) & (lo < np.interp(y, fy, fr)))
    require(under.sum() >= 4, "no supported neck section behind lower face")
    spans = hi - lo + interval
    width = float(np.median(spans[under]))
    require(2 * interval < width < np.ptp(face[:, 1:]), "ambiguous neck width")
    start = np.flatnonzero(under & (spans >= .5 * width))[0]
    flare = np.flatnonzero((y > fy[-1]) & (spans > 1.25 * width))
    band = neck[start:flare[0] if len(flare) else len(neck)]
    require(len(band) >= 8 and band[-1, 0] > fy[-1] and np.all(np.diff(band[:, 0]) < 1.5 * interval),
            "neck band does not cross the jaw continuously")
    return band, width


def ear_profile(face, ear, lock, side, interval):
    """Use only a continuous strip attached in the source. Never pin the lobe."""
    h = ear[-1, 0] - ear[0, 0]
    band = ear[(ear[:, 0] >= ear[0, 0] + .15 * h) & (ear[:, 0] <= ear[0, 0] + .70 * h)]
    def bounds(rows):
        y, left, right = rows.T
        idx = np.minimum(len(y) - 1, np.searchsorted(y, band[:, 0]))
        return left[idx], right[idx], np.isclose(y[idx], band[:, 0], rtol=0, atol=interval * .01)
    lo, hi, ok = bounds(face)
    attached = band[ok & (np.minimum(hi, band[:, 2]) > np.maximum(lo, band[:, 1]))]
    strip = max(np.split(attached, np.where(np.diff(attached[:, 0]) > 1.5 * interval)[0] + 1), key=len)
    require(len(strip) >= 3 and np.ptp(strip[:, 0]) >= .20 * h, "insufficient rest ear contact")
    margin = face[(face[:, 0] >= strip[0, 0] - h / 2) & (face[:, 0] <= strip[-1, 0] + h / 2)]
    require(len(margin) > 2 and np.all(np.diff(margin[:, 0]) < 1.5 * interval), "disconnected face edge")
    ear_edge = strip[:, [2 if side < 0 else 1, 0]]
    cheek = margin[:, [1 if side < 0 else 2, 0]]
    lo, hi, ok = bounds(lock)
    left = np.maximum(lo, band[:, 1])
    right = np.minimum(hi, band[:, 2])
    match = ok & (right > left)
    require(np.count_nonzero(match) >= 3, "no shared ear / side lock strip")
    common = np.column_stack(((left[match] + right[match]) / 2, band[match, 0]))
    return ear_edge, cheek, common


def audit(spec, profiles, face, neck, ears, locks, *, yaw=AX, pitch=AY, positive="right"):
    """Ear/lock pairs are ordered by screen x, independent of a character's L/R convention."""
    names = [face, neck, *ears, *locks]
    require(len(ears) == len(locks) == 2 and len(set(names)) == 6, "six distinct layers required")
    require(yaw != pitch and positive in ("left", "right"), "invalid head axes")
    params = spec["parameters"]
    for name in names:
        require(name in profiles, "missing layer " + name)
    for pid in (yaw, pitch):
        require(pid in params and params[pid]["min"] < params[pid]["default"] < params[pid]["max"],
                "bilateral parameter required: " + pid)
    def values(pid, t):
        p = params[pid]
        return p["default"] + np.where(t < 0, p["default"] - p["min"], p["max"] - p["default"]) * t
    def sweep(pid, regular):
        # Nonuniform corrective keys can sit entirely between uniform samples.
        p = params[pid]
        keys = {f["key"][pid] for c in spec["controls"] if set(names).intersection(c["layers"])
                for f in c["forms"] if pid in f["key"]}
        return np.unique([*regular, *((v - p["default"]) / (p["default"] - p["min"]
                          if v < p["default"] else p["max"] - p["default"]) for v in keys)])
    xs = sweep(yaw, np.linspace(-1, 1, 17))
    ys = sweep(pitch, [*np.linspace(-1, 1, 9), -.8, .8])
    x, y = np.repeat(xs, len(ys)), np.tile(ys, len(xs))
    inputs = {yaw: values(yaw, x), pitch: values(pitch, y)}
    project = field(spec, inputs, names)
    x0 = np.flatnonzero(x == 0)[np.arange(len(x)) % len(ys)]
    y0 = np.repeat(np.flatnonzero(y == 0), len(ys))
    def pose(i):
        return [float(v[i]) for v in inputs.values()]
    def width(layer):
        rows = profiles[layer]
        return float(rows[:, 2].max() - rows[:, 1].min() + 1 / spec["scale"])
    def opacity(name):
        track = spec["opacity"].get(name)
        return interpolate(track, "opacity", params, inputs) if track else np.ones(len(x))

    problems = []
    for name in (face, neck):
        require(np.min(opacity(name)) >= .5, "insufficient layer opacity: " + name)
    band, throat_width = neck_band(profiles[face], profiles[neck], 1 / spec["scale"])
    upper, top, root = project(neck, centres(band, [.1, .2, .85])).transpose(1, 0, 2)
    # Apply the jointcheck upper-neck envelope to the entire warp stack.
    # Measure relative to the moving base to cancel a common translation.
    relative = (upper - root)[:, 0]
    lateral = np.abs(relative - relative[x0]) / throat_width
    worst = np.flatnonzero(y == 0)[lateral[y == 0].argmax()]
    if lateral[worst] > .135:
        problems.append("neck/yaw-travel")
    jaw = project(face, centres(profiles[face], [.55, .75, .9])) - root[:, None, :]
    yaw_span = (jaw[:, :, 0] - jaw[x0, :, 0]).mean(axis=1)
    if positive == "left":
        yaw_span = -yaw_span
    for sign in (-1, 1):
        if sign * yaw_span[(x == sign) & (y == 0)].item() < .005 * width(face):
            problems.append("face/yaw-" + ("positive" if sign > 0 else "negative"))
    nod = np.linalg.norm(jaw - jaw[y0], axis=2).mean(axis=1) / width(face)
    follow = np.linalg.norm((top - root) - (top - root)[y0], axis=1) / throat_width
    bands = []
    for angle in xs:
        for sign in (-1, 1):
            ids = np.flatnonzero((x == angle) & (sign * y >= .5))
            i = ids[np.argmax(nod[ids])]
            bands.append(dict(at=pose(i), headWidths=float(nod[i]), neckWidths=float(follow[i])))
    # Only detect near-absence. No target amplitude, shape, or preferred expression.
    if min(b["headWidths"] for b in bands) < .002:
        problems.append("face/pitch")
    if min(b["neckWidths"] for b in bands) < .002:
        problems.append("neck/pitch-support")
    report = dict(samples=len(x), parameters=[yaw, pitch], positiveYaw=positive,
                  yaw=values(yaw, xs).tolist(), pitch=values(pitch, ys).tolist(),
                  face=face, neck=neck, response=bands, ears={},
                  neckBand=dict(width=throat_width, y=band[[0, -1], 0].tolist()),
                  upperTravelWidths=float(lateral[worst]), worstTravel=pose(worst))
    for side, ear, lock in zip((-1, 1), ears, locks):
        require(side * (centres(profiles[ear], [.5])[0, 0] - centres(profiles[face], [.5])[0, 0]) > 0,
                "ears must be ordered by screen x")
        boundary, cheek, common = ear_profile(profiles[face], profiles[ear], profiles[lock],
                                              side, 1 / spec["scale"])
        sign = side if positive == "right" else -side
        near = np.flatnonzero(x * sign <= 0)
        far = np.flatnonzero((x * sign > 0) & (x * sign <= .25))
        require(min(opacity(ear)[near]) >= .5 and min(opacity(ear)[far]) >= .5
                and min(opacity(lock)[far]) >= .5, "insufficient frontal opacity: " + ear)
        edge = project(ear, boundary)
        rim = project(face, cheek)
        overlap = []
        for i in near:
            ex, ey = edge[i].T
            fx, fy = rim[i].T
            require(np.all(np.diff(fy) > 0) and fy[0] <= ey.min() and fy[-1] >= ey.max(),
                    "cannot interpolate cheek at ear height: " + ear)
            overlap.append(side * (np.interp(ey, fy, fx) - ex))
        overlap = np.asarray(overlap)
        row, col = np.unravel_index(overlap.argmin(), overlap.shape)
        w = width(ear)
        # Permit one raster interval at contact; multiple failing rows rule out an isolated spur.
        gaps = (overlap < -1 / spec["scale"]).sum(axis=1)
        if gaps.max() >= max(2, .1 * len(boundary)):
            problems.append(ear + "/contact")
        delta = project(ear, common)[:, :, 0] - project(lock, common)[:, :, 0]
        slip = np.median(np.abs(delta[far] - delta[x0[far]]), axis=1)
        j = int(far[slip.argmax()])
        # Same ear-width envelope as jointcheck, applied to shared material at several pitches.
        if slip.max() > .35 * w:
            problems.append(ear + "/lock-slip")
        report["ears"][ear] = dict(lock=lock, earWidth=w, contactRows=len(boundary),
            nearSamples=len(near), minOverlap=float(overlap.min()), minOverlapWidths=float(overlap.min()/w),
            worstContact=pose(near[row]), sourcePoint=boundary[col].tolist(), gapRowsMax=int(gaps.max()),
            gapSamples=int(np.count_nonzero(gaps >= max(2, .1 * len(boundary)))),
            farSamples=len(far), lockSlip=float(slip.max()), lockSlipWidths=float(slip.max()/w),
            worstSlip=pose(j))
    return dict(ok=not problems, problems=problems, **report)


def check(bundle, built, face, neck, ears, locks, **options):
    bundle = Path(bundle)
    identity = verify_build(bundle, built)
    spec = read_json(bundle / "poses.json")
    folder = bundle / "layers"
    layers = read_json(folder / "layout.json")["layers"]
    profiles = {l["name"]: outline(l, folder, spec["scale"]) for l in layers
                if l["name"] in (face, neck, *ears, *locks)}
    result = audit(spec, profiles, face, neck, ears, locks, **options)
    return dict(scope="verified build; bilinear design probes only; no rendered or human verdict",
                build=identity, checkSHA256=digest(__file__), **result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("built", type=Path)
    for role in ("face", "neck"):
        parser.add_argument("--" + role, required=True)
    for role in ("ears", "locks"):
        parser.add_argument("--" + role, required=True, nargs=2, metavar=("SCREEN_LEFT", "SCREEN_RIGHT"))
    parser.add_argument("--yaw", default=AX)
    parser.add_argument("--pitch", default=AY)
    parser.add_argument("--positive", choices=("left", "right"), default="right", help="positive yaw direction")
    args = parser.parse_args(argv)
    try:
        result = check(**vars(args))
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        print(json.dumps(dict(ok=False, invalid=str(error)), ensure_ascii=True))
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
