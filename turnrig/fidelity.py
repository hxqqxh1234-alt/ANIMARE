"""Image-stage comparisons in the same pixel coordinates.

Optional production QA (numpy + OpenCV). No score accepts a character.
Give this module the same background, eye state, camera and crop on both
sides. Register using unaffected landmarks *before* measuring edges.
"""
import cv2 as cv
import numpy as np


def recover_foreground(original, underlay, coverage, *, ceiling=None):
    """Recover straight RGBA for an annotated stroke over its repainted base.

    Inputs are registered uint8 arrays in the compositor's blend space. The
    caller decides pixel ownership and provides coverage. Anti-aliased RGB
    from a flattened drawing must not be multiplied by that coverage again.
    Raise positive coverage only to the minimum representable in RGB gamut.
    A cap can protect ambiguous intersections from inheriting the wrong ink.
    Zero coverage always stays transparent. Audit the result in motion too.
    """
    target, base, alpha = map(np.asarray, (original, underlay, coverage))
    if (target.ndim != 3 or target.shape[-1] != 3 or target.shape != base.shape
            or alpha.shape != target.shape[:2] or alpha.size == 0
            or any(t.dtype != np.uint8 for t in (target, base, alpha))):
        raise ValueError("expected registered uint8 RGB, RGB, alpha")
    if ceiling is not None:
        ceiling = np.asarray(ceiling)
        if ceiling.shape != alpha.shape or ceiling.dtype != np.uint8 or (ceiling < alpha).any():
            raise ValueError("invalid coverage ceiling")
    fg = np.zeros((*alpha.shape, 4), np.uint8)
    mask = alpha != 0
    bg = base[mask].astype(np.int32)
    delta = target[mask].astype(np.int32) - bg
    room = np.maximum(1, np.where(delta < 0, bg, 255-bg))
    required = ((255*np.abs(delta) + room-1)//room).max(axis=1)
    weight = np.maximum(required, alpha[mask])
    if ceiling is not None:
        weight = np.minimum(weight, ceiling[mask])
    rgb = bg + 255. * delta / weight[:, None]
    fg[mask, :3] = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
    fg[mask, 3] = weight
    return fg


def edge_metrics(before, after, *, region=None, contrast=12.0):
    """DETAIL-01 gradient strength and aligned retention, plus a dropout count.

    A shifted or doubled stroke may have perfect strength but poor alignment.
    Flat regions cannot prove detail retention. Return None instead of 100%.
    """
    a, b = np.asarray(before), np.asarray(after)
    if (a.shape != b.shape or a.ndim != 3 or not a.size or a.shape[2] != 3 or a.dtype != np.uint8
            or b.dtype != np.uint8 or not np.isfinite(contrast) or contrast <= 0):
        raise ValueError("expected registered uint8 RGB images and positive contrast")
    if region is None:
        region = np.ones(a.shape[:2], dtype=bool)
    else:
        region = np.asarray(region, dtype=bool)
        if region.shape != a.shape[:2] or not region.any():
            raise ValueError("empty or misaligned region")

    def gradients(rgb):
        gray = cv.cvtColor(rgb.astype(np.float32), cv.COLOR_RGB2GRAY)
        return np.dstack([cv.Sobel(gray, -1, i, 1-i, scale=.125) for i in (1, 0)])[region].astype(float)

    g, h = gradients(a), gradients(b)
    power = (g*g).sum(1)
    focus = power >= contrast**2
    delta = np.abs(a[region].astype(np.int16) - b[region])
    result = dict(pixels=len(delta), samples=int(focus.sum()), mae=float(delta.mean()),
                  peak=int(delta.max()), changed=int((delta.max(1) > 8).sum()),
                  strength=None, aligned=None, weakened=None)
    if focus.any():
        projection = (g[focus]*h[focus]).sum(1)
        result.update(strength=float(np.sqrt((h*h).sum()/power.sum())),
                      aligned=float(projection.sum()/power[focus].sum()),
                      weakened=int((projection < .5*power[focus]).sum()))
    return result


def trace_stages(stages, regions, *, min_aligned, max_weak, contrast=12., min_samples=8, matte=None):
    """Locate the first suspect transition, including cumulative loss.

    stages is an ordered mapping of registered, background-composited RGB
    frames. Keep output-resolution comparisons in a separate chain. Limits
    route a crop for review, never grade the whole character. A reference
    cutout alpha also checks strong edges touching a non-opaque neighbour.
    """
    if (len(stages) < 2 or not regions or not np.isfinite([min_aligned, max_weak]).all()
            or not 0 < min_aligned <= 1 or not 0 <= max_weak <= 1
            or type(min_samples) is not int or min_samples < 1):
        raise ValueError("expected stages, regions and explicit review limits")
    images = [(name, np.asarray(image)) for name, image in stages.items()]
    shape = images[0][1].shape
    if any(arr.shape != shape or arr.dtype != np.uint8 or arr.ndim != 3 or arr.shape[2] != 3
           for _, arr in images):
        raise ValueError("stage registration or format mismatch")
    if matte is not None:
        matte = np.asarray(matte)
        if matte.shape != shape[:2] or matte.dtype != np.uint8:
            raise ValueError("expected registered uint8 matte")
    rows = {}
    for name, (x, y, right, bottom) in regions.items():
        if (any(type(i) is not int for i in (x, y, right, bottom))
                or not (0 <= x < right <= shape[1] and 0 <= y < bottom <= shape[0])):
            raise ValueError("invalid crop: " + name)
        first = None
        chain = []
        ref = images[0][1][y:bottom, x:right]
        boundary = None
        if matte is not None:
            patch = matte[y:bottom, x:right]
            boundary = cv.erode(patch, np.ones((3, 3), np.uint8)) < 255
        previous = ref
        for i, (label, frame) in enumerate(images[1:]):
            current = frame[y:bottom, x:right]
            step = edge_metrics(previous, current, contrast=contrast)
            total = edge_metrics(ref, current, contrast=contrast) if i else step
            edge_step = edge_total = None
            if boundary is not None and boundary.any():
                edge_step = edge_metrics(previous, current, region=boundary, contrast=contrast)
                edge_total = edge_metrics(ref, current, region=boundary, contrast=contrast) if i else edge_step
            reason = None
            for check, tag in ((step, "step"), (total, "total"),
                               (edge_step, "boundaryStep"), (edge_total, "boundaryTotal")):
                if check is None or (tag.startswith("boundary") and check["samples"] < min_samples):
                    continue
                if check["samples"] < min_samples:
                    reason = "insufficient"
                elif check["aligned"] < min_aligned or check["weakened"] > max_weak*check["samples"]:
                    reason = tag
                if reason:
                    break
            row = dict(before=images[i][0], after=label, step=step, total=total, review=reason,
                       boundaryStep=edge_step, boundaryTotal=edge_total)
            if reason and first is None:
                first = dict(before=row["before"], after=label, reason=reason)
            chain.append(row)
            previous = current
        rows[name] = dict(first=first, stages=chain)
    return rows


def stage_report(stages, regions, folder, *, min_aligned, max_weak, contrast=12., min_samples=8, matte=None):
    """Write one strip per region at the first warning or the final step.

    Left to right: source, before, after, absolute step difference x3, final.
    The hashes identify the composited pixel arrays, not their container files.
    """
    from pathlib import Path
    from hashlib import sha256
    from PIL import Image
    from .model import write_json
    settings = dict(min_aligned=min_aligned, max_weak=max_weak, contrast=contrast, min_samples=min_samples)
    rows = trace_stages(stages, regions, matte=matte, **settings)
    images = {name: np.asarray(im) for name, im in stages.items()}
    labels = list(images)
    result = dict(limits=settings, order=labels, size=list(images[labels[0]].shape[1::-1]),
                  matte=sha256(np.asarray(matte).tobytes()).hexdigest() if matte is not None else None,
                  rgb={k: sha256(arr.tobytes()).hexdigest() for k, arr in images.items()}, regions=rows)
    folder = Path(folder)
    folder.mkdir()
    for i, (name, row) in enumerate(rows.items(), 1):
        box = regions[name]
        x, y, right, bottom = box
        view = row["first"] or row["stages"][-1]
        a, b = view["before"], view["after"]
        first, before, after, last = [images[key][y:bottom, x:right] for key in (labels[0], a, b, labels[-1])]
        diff = np.minimum(255, 3*np.abs(before.astype(np.int16)-after)).astype(np.uint8)
        strip = np.concatenate((first, before, after, diff, last), axis=1)
        row.update(box=box, sheet=f"{i:02d}.png", pair=[a, b])
        Image.fromarray(strip).save(folder/row["sheet"])
    write_json(folder/"trace.json", result, pretty=True)
    return result


def surface_noise(rgb, region, radius):
    """Contrast in a clean skin patch at two scales, excluding outside ink.

    This is a differential diagnostic only. Flat paint can have zero
    noise and still be wrong. Compare matching material, lighting and poses.
    """
    rgb, mask = np.asarray(rgb), np.asarray(region, bool)
    if (rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8
            or mask.shape != rgb.shape[:2] or mask.sum() < 32
            or not np.isfinite(radius) or radius <= 0):
        raise ValueError("need a registered RGB patch, support and positive scale")
    luminance = cv.cvtColor(rgb.astype(np.float32), cv.COLOR_RGB2GRAY)
    weights = mask.astype(np.float32)
    def average(sigma):
        den = cv.GaussianBlur(weights, (0, 0), sigma, borderType=cv.BORDER_CONSTANT)
        val = cv.GaussianBlur(luminance*weights, (0, 0), sigma, borderType=cv.BORDER_CONSTANT)
        return val / np.maximum(den, 1.e-6), den
    fine, _ = average(radius)
    broad, support = average(radius*3)
    inside = mask & (support > .65)
    if inside.sum() < 32:
        raise ValueError("insufficient interior at this spatial scale")
    detail = fine[inside]-broad[inside]
    return dict(pixels=int(inside.sum()), rms=float(np.sqrt(np.mean(detail**2))),
                p95=float(np.percentile(np.abs(detail), 95)), radius=float(radius))


def mesh_coverage(xy, tris, width, height):
    """Which texel centres lie inside at least one of the source triangles?"""
    return mesh_grid(xy, tris, width, height)


def mesh_grid(xy, tris, width, height, values=None):
    """Rasterize a material map at pixel centres using triangle interpolation.

    Use UV pixels as xy and posed vertices as values for material tracking.
    Reverse these inputs to sample a cover. Unmapped centres return NaN.
    Without values return just the coverage. Assumes an unfolded mesh.
    """
    points, faces = np.asarray(xy, dtype=float), np.asarray(tris)
    if (points.ndim != 2 or points.shape[1] != 2 or not np.isfinite(points).all()
            or faces.ndim != 2 or faces.shape[1] != 3 or faces.dtype.kind not in 'iu'
            or faces.size == 0 or faces.min() < 0 or faces.max() >= len(points)
            or width < 1 or height < 1):
        raise ValueError("invalid texture or topology")
    if values is not None:
        values = np.asarray(values, float)
        if values.shape != points.shape or not np.isfinite(values).all():
            raise ValueError("invalid vertex values")
        out = np.full((height, width, 2), np.nan, np.float32)
    else:
        out = np.zeros((height, width), dtype=bool)
    triangles = points[faces]
    candidates = faces[(triangles.max(1) > 0).all(1) & (triangles.min(1) < [width,height]).all(1)]
    for indices, tri in zip(candidates, points[candidates]):
        lo, top = np.maximum(0, np.floor(tri.min(0))).astype(int)
        hi, bottom = np.minimum((width, height), np.ceil(tri.max(0))).astype(int)
        if hi <= lo or bottom <= top:
            continue
        a, b, c = tri
        ab, ac = b-a, c-a
        det = ab[0]*ac[1] - ac[0]*ab[1]
        if abs(det) < 1e-9:
            continue
        x = np.arange(lo, hi)[None, :] + .5 - a[0]
        y = np.arange(top, bottom)[:, None] + .5 - a[1]
        s = (ac[1]*x - ac[0]*y) / det
        t = (ab[0]*y - ab[1]*x) / det
        keep = (s >= -1e-7) & (t >= -1e-7) & (s+t <= 1.0000001)
        patch = out[top:bottom, lo:hi]
        if values is None:
            patch |= keep
        elif keep.any():
            u, v, w = values[indices]
            patch[keep] = u+s[keep,None]*(v-u)+t[keep,None]*(w-u)
    return out


def sample_cover(positions, xy, triangles, texture_xy, alpha, *, scale=2):
    """Sample a moved cover at registered material positions in canvas pixels.

    Rasterize only the requested region. UVs in texture pixels, top-left,
    texel centres at half-integers. Returns approximate coverage in [0, 1]
    or NaN for an unmapped backing. Handle opacity and clips at the caller.
    """
    grid, alpha = np.asarray(positions), np.asarray(alpha)
    if (grid.ndim != 3 or grid.shape[-1] != 2 or alpha.ndim != 2 or alpha.dtype != np.uint8
            or not alpha.size or type(scale) is not int or scale < 1):
        raise ValueError("expected a point grid, alpha texture and positive integer scale")
    good = np.isfinite(grid).all(axis=-1)
    if not good.any():
        raise ValueError("no mapped samples")
    origin = np.floor(grid[good].min(axis=0))-1
    extent = np.ceil((grid[good].max(axis=0)-origin+1)*scale)
    if max(extent) >= 32767 or np.prod(extent) > 16_000_000:
        raise ValueError("use a smaller motion window")
    uv = mesh_grid((np.asarray(xy)-origin)*scale, triangles, *extent.astype(int), values=texture_xy)
    def sample(field, coord):
        address = np.where(np.isfinite(coord), coord-.5, -1).astype(np.float32)
        return cv.remap(field, address, None, cv.INTER_LINEAR, borderMode=cv.BORDER_CONSTANT)
    cover = sample(alpha, uv).astype(np.float32)/255
    result = sample(cover, (grid-origin)*scale)
    result[~good] = np.nan
    return result


def shape_metrics(rest, posed):
    """Fit only translation, proper rotation and uniform scale to a rigid detail.

    Report anisotropy, reflection and worst residual separately. Perspective,
    intentional foreshortening and absolute attachment still need a reference.
    """
    a, b = np.asarray(rest, dtype=float), np.asarray(posed, dtype=float)
    if (a.shape != b.shape or a.ndim != 2 or a.shape[1] != 2 or len(a) < 3
            or not np.isfinite(a).all() or not np.isfinite(b).all()):
        raise ValueError("expected matching 2D material points")
    d = b.mean(0) - a.mean(0)
    a, b = a-a.mean(0), b-b.mean(0)
    if np.linalg.matrix_rank(a) < 2:
        raise ValueError("need non-collinear rest points")
    affine = np.linalg.lstsq(a, b, rcond=None)[0]
    singular = np.linalg.svd(affine, compute_uv=False)
    u, _, vt = np.linalg.svd(a.T @ b)
    reflected = bool(np.linalg.det(affine) < 0)
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] *= -1
    rotated = a @ u @ vt
    scale = (b*rotated).sum() / (a*a).sum()
    span = float(np.linalg.norm(np.ptp(a, axis=0)))
    bend = float(np.linalg.norm(b-a@affine, axis=1).max())
    return dict(translation=d.tolist(), scale=float(scale), reflected=reflected,
                singular=singular.tolist(),
                anisotropy=float(singular[0]/singular[-1]) if singular[-1] > 1e-10 else None,
                affineResidual=bend, affineFraction=bend/span, span=span,
                residual=float(np.linalg.norm(b-scale*rotated, axis=1).max()))


def material_map(vertices, triangles, points):
    """Bind canvas landmarks once, then read the same material in every pose.

    Returns a callable on a deformed copy of the vertex array. Do not silently
    snap a missing probe to an unrelated triangle. Prefer the most interior
    triangle for a point on a seam. Avoid a probes x full mesh allocation.
    """
    xy, faces, probes = np.asarray(vertices, float), np.asarray(triangles), np.asarray(points, float)
    if (xy.ndim != 2 or xy.shape[1] != 2 or faces.ndim != 2 or faces.shape[1] != 3
            or faces.dtype.kind not in 'iu' or not len(faces) or faces.min() < 0 or faces.max() >= len(xy)
            or probes.ndim != 2 or probes.shape[1] != 2 or not len(probes)
            or not np.isfinite(xy).all() or not np.isfinite(probes).all()):
        raise ValueError("invalid triangles or landmarks")
    a, b, c = xy[faces].transpose(1, 0, 2)
    def cross(p, q):
        return p[..., 0]*q[..., 1]-p[..., 1]*q[..., 0]
    den = cross(b-a, c-a)
    valid = np.abs(den) > 1.e-10
    if not valid.any():
        raise ValueError("no valid triangles")
    a, b, c, den, faces = (v[valid] for v in (a, b, c, den, faces))
    select, weights = [], []
    for p in probes:
        u = cross(p-a, c-a)/den
        v = cross(b-a, p-a)/den
        coef = np.stack([1-u-v, u, v], axis=1)
        index = np.argmax(coef.min(axis=1))
        if coef[index].min() < -1.e-6:
            raise ValueError("landmark outside the material mesh")
        select.append(faces[index])
        weights.append(coef[index])
    select, weights = np.asarray(select), np.asarray(weights)

    def evaluate(posed):
        values = np.asarray(posed, float)
        if values.shape != xy.shape or not np.isfinite(values).all():
            raise ValueError("invalid posed vertices")
        return (values[select]*weights[:, :, None]).sum(axis=1)
    return evaluate


def main():
    """Compare a sequence in one coordinate system without resampling."""
    import argparse
    import json
    from pathlib import Path
    from PIL import Image
    from .bundle import local_file
    from .model import read_json, require
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plan = read_json(args.plan)
    require(set(plan)-{"matte"} == {"stages", "regions", "paper", "limits"}, "invalid stage plan")
    paper = plan["paper"]
    require(len(paper) == 3 and all(type(i) is int and 0 <= i <= 255 for i in paper), "expected RGB paper")
    images = {}
    matte = None
    for name, filename in plan["stages"]:
        require(isinstance(name, str) and name and name not in images, "need distinct stage names")
        with Image.open(local_file(args.plan.parent, filename)) as im:
            rgba = im.convert("RGBA")
            if name == plan.get("matte"):
                require("A" in im.getbands() or "transparency" in im.info, "matte needs an alpha channel")
                matte = rgba.getchannel("A")
            flat = Image.new("RGB", im.size, tuple(paper))
            flat.paste(rgba, mask=rgba.getchannel("A"))
            images[name] = flat
    require("matte" not in plan or matte is not None, "unknown matte stage")
    data = stage_report(images, plan["regions"], args.output, matte=matte, **plan["limits"])
    print(json.dumps({k: r["first"] for k, r in data["regions"].items() if r["first"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
