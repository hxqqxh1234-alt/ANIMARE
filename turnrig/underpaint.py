"""Local, motion-aware reconstruction of covered material. No character data.

Mask coordinates refer to the same source crop. A motion budget is a
conservative bound relative to *this base*. Independently moving covers
need independent bounds. Use at source resolution, before atlas packing.
"""
import cv2 as cv
import numpy as np


def _alpha(mask, shape):
    arr = np.asarray(mask)
    if arr.shape != shape or arr.ndim != 2 or not arr.size or arr.dtype != np.uint8:
        raise ValueError("expected registered uint8 coverage masks")
    return arr


def reveal_zone(footprint, covers, *, guard=0, seam=0):
    """Max exposure from independently translated covers, including fixed ones.

    Each item is (alpha, (x_min, x_max, y_min, y_max)), integer canvas pixels.
    A fixed occluder has four zeros. Guard adds a safety margin to moving
    covers only. Seam includes adjacent samples at a resampled edge, still
    excluding always-opaque covers. For rotation/warps use outward-rounded
    displacement bounds over the region. This is an envelope, not a claim
    that all poses occur. The footprint must include intended missing pixels.
    """
    size = np.shape(footprint)
    base = _alpha(footprint, size)
    if not np.any(base) or any(type(v) is not int or not 0 <= v <= max(size) for v in (guard, seam)):
        raise ValueError("invalid footprint or guard")
    now = np.ones(size, np.float32)
    possible = now.copy()
    count = 0
    for layer, bounds in covers:
        a = _alpha(layer, size)
        l, r, t, b = bounds
        if (any(type(v) is not int for v in bounds) or not (l <= 0 <= r and t <= 0 <= b)):
            raise ValueError("relative displacement must include the reference pose")
        count += 1
        if guard and any(bounds):
            l, r, t, b = l-guard, r+guard, t-guard, b+guard
        # At (x,y), all possible source samples are in [x-r,x-l] x [y-b,y-t].
        if max(-l, r) >= size[1] or max(-t, b) >= size[0]:
            remaining = np.zeros_like(a)
        else:
            kernel = cv.getStructuringElement(cv.MORPH_RECT, (r-l+1, b-t+1))
            remaining = cv.erode(a, kernel, anchor=(r, b), borderType=cv.BORDER_CONSTANT, borderValue=0)
        now *= 1 - a / 255.
        possible *= 1 - remaining / 255.
    if not count:
        raise ValueError("missing occluders")
    delta = possible-now
    if seam:
        kernel = cv.getStructuringElement(cv.MORPH_RECT, (2*seam+1, 2*seam+1))
        delta = np.minimum(possible, cv.dilate(delta, kernel))
    return np.rint(np.clip(delta, 0, 1)*base).astype(np.uint8)


def _rgb(inputs, mask):
    rgb = np.asarray(inputs)
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("expected uint8 RGB")
    return rgb, _alpha(mask, rgb.shape[:2])


def smooth_surface(rgb, samples, repair, *, variation_limit=8., extension=3., curved=True):
    """Extrapolate *only* a continuous, low-texture material.

    Fit a robust colour plane on trusted source pixels. Only allow a quadratic
    for a surrounded repair with demonstrably lower scatter. Limit output to
    the central range plus a small margin. Reject large fit scatter.
    Never include moving shadows, ink or a different material in samples.
    Preserve all pixels outside repair. Return diagnostics with the image.
    """
    src, alpha = _rgb(rgb, repair)
    trusted = _alpha(samples, alpha.shape) >= 200
    edit = alpha > 0
    if (not edit.any() or np.any(trusted & edit) or trusted.sum() < 32
            or not np.isfinite([variation_limit, extension]).all()
            or variation_limit <= 0 or extension < 0):
        raise ValueError("need separate trusted samples and repair area with valid colour limits")
    y, x = np.where(trusted)
    origin = np.array([x.mean(), y.mean()])
    scale = np.array([x.std(), y.std()])
    if np.min(scale) < .5:
        raise ValueError("samples do not span the surface")

    def design(yy, xx, quadratic):
        u, v = ((np.column_stack((xx, yy))-origin)/scale).T
        cols = (u, v, np.ones(len(xx)))
        return np.column_stack(cols + ((u*u, u*v, v*v) if quadratic else ()))

    data = src[trusted].astype(float)
    d = design(y, x, False)
    if np.linalg.cond(d) > 40:
        raise ValueError("ill-conditioned sample geometry")
    def fit(matrix):
        # Initialise from a robust location to avoid sparse, high-leverage ink.
        error = np.max(abs(data-np.median(data, axis=0)), axis=1)
        for _ in range(5):
            cutoff = max(2., 2.5*float(np.median(error)))
            w = np.minimum(1., cutoff/np.maximum(.001, error))[:, None]
            coef = np.linalg.lstsq(matrix*w, data*w, rcond=None)[0]
            error = np.max(abs(data-matrix@coef), axis=1)
        return coef, error <= max(2., 3.*np.median(error)), float(np.percentile(error, 80))

    coef, inliers, scatter = fit(d)
    if scatter > variation_limit or inliers.sum() < 24 or np.linalg.cond(d[inliers]) > 40:
        raise ValueError("not a smooth material or contaminated samples")
    plane_error = scatter
    quadratic = False
    if curved and scatter > .5 and inliers.sum() >= 96:
        hull = cv.convexHull(np.column_stack((x, y))[inliers].astype(np.int32))
        outside = cv.fillConvexPoly(np.ones_like(alpha), hull, 0)
        # Allow pixel rounding along a convex edge, never an open-ended fill.
        if (outside[edit].mean() <= .05 and
                cv.distanceTransform(outside, cv.DIST_L2, 5)[edit].max() <= max(1., scale.min()*.15)):
            design2 = design(y, x, True)
            candidate, good, score = fit(design2)
            if (score < scatter*.8 and good.sum() >= .9*inliers.sum()
                    and np.linalg.cond(design2[good]) <= 40):
                coef, inliers, scatter = candidate, good, score
                quadratic = True
    low, high = np.percentile(data[inliers], [2, 98], axis=0)
    yy, xx = np.where(edit)
    raw = design(yy, xx, quadratic)@coef
    limited = np.clip(raw, np.maximum(low-extension, 0), np.minimum(high+extension, 255))
    blend = alpha[edit, None]/255.
    out = src.copy()
    out[edit] = np.rint(src[edit]*(1-blend)+limited*blend).astype(np.uint8)
    return out, dict(samples=len(data), inliers=int(inliers.sum()), edited=len(xx),
                     fit="quadratic" if quadratic else "plane", planeResidual80=plane_error,
                     residual80=scatter, clipped=int((np.abs(raw-limited) > .5).any(axis=1).sum()),
                     colourRange=[low.tolist(), high.tolist()])


def crossed_surface(rgb, samples, repair):
    """Predict a local repeating field using *complete visible* rows/columns.

    Centred, truncated CUR on two disjoint crosses. Accept only when
    both predict the held-out paint and agree inside. For an occluding
    object that spans the crop or a poorly conditioned field use another
    method. This cannot prove whether an unobserved mark exists.
    """
    src, area = _rgb(rgb, repair)
    trusted = _alpha(samples,area.shape) == 255
    write = area != 0
    if not write.any() or np.any(write & trusted):
        raise ValueError('need disjoint receiver samples and repair')
    y,x = np.where(write)
    def lines(mask,idx):
        full = np.flatnonzero(mask)
        if (len(full) < 8 or (full < idx.min()).sum() < 3 or
                (full > idx.max()).sum() < 3):
            raise ValueError('need surrounding rows and columns')
        return full[np.linspace(0,len(full)-1,min(len(full),64)).round().astype(int)]
    rows,cols = lines(trusted.all(1),y),lines(trusted.all(0),x)
    def fit(r,c):
        # No read of non-sample values in either factor.
        across = src[:,c,:].astype(float)
        down = src[r,:,:].astype(float)
        h,v = across.mean(1,keepdims=True),down.mean(0,keepdims=True)
        mean = h[r].mean(0)
        left = across-h-v[:,c]+mean
        right = down-v-h[r]+mean
        pred = h+v-mean
        ranks = []
        for i in range(3):
            u,s,vt = np.linalg.svd(left[r,:,i],full_matrices=False)
            use = s > .48*np.sqrt(len(r)*len(c))
            rank = int(use.sum())
            if rank > min(8,len(s)//2):
                raise ValueError('complex field')
            if rank:
                a = left[:,:,i] @ (vt[use].T/s[use])
                pred[:,:,i] += a @ (u[:,use].T @ right[:,:,i])
            ranks.append(rank)
        check = trusted.copy()
        check[r,:] = False
        check[:,c] = False
        delta = np.max(np.abs(pred[check]-src[check]),axis=1)
        high = float(np.percentile(delta,97))
        if high > 4. or np.mean(delta) > 1.8:
            raise ValueError('does not explain surrounding paint')
        return pred[write], high, ranks
    a,e1,r1 = fit(rows[::2],cols[::2])
    b,e2,r2 = fit(rows[1::2],cols[1::2])
    diff = float(np.percentile(np.abs(a-b).max(1),95))
    if diff > 4. or not np.isfinite(diff) or np.max(np.abs(a-b)) > 14.:
        raise ValueError('unstable interior')
    out = src.copy()
    out[write] = np.rint((a+b)*.5).clip(0,255).astype('uint8')
    return out, dict(fit='cross',ranks=[r1,r2],held97=max(e1,e2),disagreement95=diff)


def continue_line(rgb, repair, controls, colour, width):
    """Continue an annotated cubic stroke through the gap at subpixel width."""
    src, area = _rgb(rgb, repair)
    pts = np.asarray(controls, float)
    ink = np.asarray(colour, float)
    if (pts.shape != (4, 2) or ink.shape != (3,) or not np.isfinite(pts).all()
            or not np.isfinite(ink).all() or np.any(ink < 0) or np.any(ink > 255)
            or not np.isfinite(width) or not 0 < width <= max(area.shape)):
        raise ValueError("expected four finite control points, RGB ink and positive width")
    length = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
    if length < .01 or length > 10*sum(area.shape):
        raise ValueError("invalid stroke length")
    lo, top = np.maximum(0, np.floor(pts.min(0)-width-2)).astype(int)
    hi, bottom = np.minimum(area.shape[::-1], np.ceil(pts.max(0)+width+3)).astype(int)
    if hi <= lo or bottom <= top:
        raise ValueError("stroke misses crop")
    # Distance from centres to a sampled cubic, with a one-pixel transition.
    # Use small segment boxes so a long diagonal is not sampled as an image.
    u = np.linspace(0, 1, max(12, int(np.ceil(length/2))))[:, None]
    path = np.hstack(((1-u)**3, 3*u*(1-u)**2, 3*u*u*(1-u), u**3)) @ pts
    alpha = np.zeros_like(area, np.float32)
    r = .5*width+.5
    for p, q in zip(path, path[1:]):
        a, b = np.maximum([lo, top], np.floor(np.minimum(p, q)-r)).astype(int)
        c, d = np.minimum([hi, bottom], np.ceil(np.maximum(p, q)+r+1)).astype(int)
        if c <= a or d <= b:
            continue
        row, col = np.ogrid[b:d, a:c]
        x, y = col-p[0], row-p[1]
        v = q-p
        t = np.clip((x*v[0]+y*v[1])/max(1.e-12, v@v), 0, 1)
        dist = np.hypot(x-t*v[0], y-t*v[1])
        cap = np.minimum(min(width, 1.), r-dist)
        alpha[b:d, a:c] = np.maximum(alpha[b:d, a:c], cap)
    alpha *= area / 255.
    keep = alpha > 0
    if not keep.any():
        raise ValueError("stroke misses repair area")
    out = src.copy()
    t = alpha[keep, None]
    out[keep] = np.rint(src[keep]*(1-t)+ink*t).astype(np.uint8)
    return out


def split_batch(original, jobs):
    """Lift independent painted details from opaque, registered artwork.

    Each job describes one crop in source pixels. Coverage owns the stroke,
    repair clears its entire baked footprint, material marks one continuous
    opaque surface, and samples are clean paint from within that surface.
    Alternatively pass an independently prepared underlay (e.g. hair).
    Jobs may share samples, never another job's edited area. Overlaps need
    separate stages in occlusion order. Output is the full RGB base, local
    RGBA tiles at the supplied box origins, and per-job reconstruction data.
    """
    from .fidelity import recover_foreground
    rgb = np.asarray(original)
    if (rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8 or not jobs):
        raise ValueError("need RGB source and nonempty jobs")
    edited = np.zeros(rgb.shape[:2], bool)
    tiles, checks = {}, {}
    allowed = {"box", "coverage", "repair", "material", "samples", "underlay", "maxAlphaLift", "lines"}
    for name, job in jobs.items():
        if (not name or set(job)-allowed or ("samples" in job) == ("underlay" in job)
                or ("samples" in job) != ("material" in job)):
            raise ValueError("specify one backing method for each split")
        x, y, r, b = job["box"]
        if (any(type(v) is not int for v in (x, y, r, b)) or not
                (0 <= x < r <= rgb.shape[1] and 0 <= y < b <= rgb.shape[0])):
            raise ValueError("invalid split box: "+name)
        footprint = edited[y:b, x:r]
        repair = _alpha(job["repair"], footprint.shape)
        coverage = _alpha(job["coverage"], footprint.shape)
        if (not coverage.any() or np.any((coverage > 0) & (repair != 255))
                or np.any(footprint & (repair > 0))):
            raise ValueError("empty, uncleared or overlapping split: "+name)
        if "samples" in job:
            material = _alpha(job["material"], footprint.shape)
            anchors = _alpha(job["samples"], footprint.shape)
            if np.any(((repair > 0) | (anchors >= 200)) & (material < 245)):
                raise ValueError("repair or sample crosses material boundary: "+name)
        footprint |= repair > 0
    base = rgb.copy()
    for name, job in jobs.items():
        x, y, r, b = job["box"]
        source = rgb[y:b, x:r]
        repair, coverage = np.asarray(job["repair"]), np.asarray(job["coverage"])
        if "samples" in job:
            samples = _alpha(job["samples"], coverage.shape)
            if np.any(edited[y:b, x:r] & (samples >= 200)):
                raise ValueError("anchor on a lifted detail: "+name)
            try:
                back, detail = smooth_surface(source, samples, repair)
            except ValueError as exc:
                raise ValueError(f"{exc}: {name}") from exc
        else:
            supplied, _ = _rgb(job["underlay"], repair)
            mix = repair[:, :, None]/255.
            back = np.rint(supplied*mix+source*(1-mix)).astype(np.uint8)
            detail = dict(fit="provided")
        for stroke in job.get("lines", []):
            back = continue_line(back, repair, **stroke)
        lift = job.get("maxAlphaLift", 0)
        if type(lift) is not int or not 0 <= lift <= 255:
            raise ValueError("invalid coverage headroom: "+name)
        cap = np.minimum(coverage.astype(np.int16)+lift, 255).astype(np.uint8)
        tile = recover_foreground(source, back, coverage, ceiling=cap)
        weight = tile[:, :, 3:]/255.
        combined = np.rint(tile[:, :, :3]*weight+back*(1-weight))
        changed = repair > 0
        diff = np.abs(combined[changed]-source[changed])
        alpha_change = tile[:, :, 3]-coverage
        checks[name] = dict(box=list(job["box"]), surface=detail, ink=int((coverage > 0).sum()),
                            lifted=int((alpha_change > 0).sum()), maxLift=int(alpha_change.max()),
                            mae=float(diff.mean()), peak=int(diff.max()),
                            aboveOne=int((diff.max(axis=1) > 1).sum()))
        base[y:b, x:r][changed] = back[changed]
        tiles[name] = tile
    return base, tiles, checks
