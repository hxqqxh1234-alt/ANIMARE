"""Review closed negative space in a *local* rough foreground.

Mark the interior of an opening, not the frame. For each point we find
the smallest colour tolerance that would let the connected component
escape to the outside. Grow well below it, then estimate the mixed edge.
Proposals use visible pixels only. No proposal becomes a hole by default.
"""
import cv2 as cv
import numpy as np
from .aperture import _error, _nearest, _inner_band
from .underpaint import _rgb, _alpha


def _centres(src, solid):
    """Prefer interiors persisting through several luminance thresholds."""
    gray = cv.cvtColor(src, cv.COLOR_RGB2GRAY)
    ranked = {}
    for t in range(18, 250, 18):
        for part in (gray < t, gray >= t):
            _, labels, stats, _ = cv.connectedComponentsWithStats(
                (part & solid).astype('uint8'), connectivity=4)
            for i, (x,y,w,h,n) in enumerate(stats.tolist()[1:], 1):
                if n < 6 or not x*y or x+w == gray.shape[1] or y+h == gray.shape[0]:
                    continue
                section = (labels[y:y+h,x:x+w] == i).astype('uint8')
                d = cv.distanceTransform(cv.copyMakeBorder(section, 1,1,1,1, cv.BORDER_CONSTANT),
                                         cv.DIST_L2, 5)[1:-1,1:-1]
                v,u = np.where(d == d.max())
                j = np.argmin((u-u.mean())**2 + (v-v.mean())**2)
                xy = (int(x+u[j]), int(y+v[j]))
                ranked[xy] = ranked.get(xy,0.) + float(d.max())
    return sorted(ranked, key=ranked.get, reverse=True)


def _trace(src, alpha, xy, lock, gradient=False):
    x,y = xy
    delta = _error(src, src[y,x])
    solid = alpha == 255
    available = alpha >= 128
    inner = cv.erode(available.astype('uint8'), cv.getStructuringElement(cv.MORPH_CROSS,(3,3)),
                     borderType=cv.BORDER_CONSTANT, borderValue=0) > 0

    # OpenCV expects a writable plane even for mask-only flood fill.
    if gradient:
        work = np.array(src, order='C', copy=True)

    def region(threshold, domain):
        if gradient:
            blocked = cv.copyMakeBorder((~domain).astype('uint8'), 1,1,1,1, cv.BORDER_CONSTANT)
            cv.floodFill(work, blocked, xy, 0, (threshold,)*3, (threshold,)*3,
                         flags=4 | cv.FLOODFILL_MASK_ONLY | (2 << 8))
            return blocked[1:-1,1:-1] == 2
        mask = np.ascontiguousarray((delta <= threshold) & domain, dtype=np.uint8)
        cv.floodFill(mask, None, xy, 2, flags=4)
        return mask == 2

    # Escape to an air edge or the crop boundary is monotone in tolerance.
    lo, hi = 0, 256
    while lo + 1 < hi:
        t = (lo+hi)//2
        if (region(t, available) & ~inner).any():
            hi = t
        else:
            lo = t
    report = dict(xy=list(xy), escape=hi, gradient=gradient)
    if gradient:
        # Local steps can follow an arbitrarily long ramp. Also cap the
        # total drift so a transition cannot cross into unrelated paint.
        threshold = min(46, max(1, hi//2))
        solid = solid & (delta <= 100)
        available = available & (delta <= 100)
    else:
        threshold = min(60, max(3, int(.32 * hi)))
    wide = region(threshold, available)
    if hi <= (2 if gradient else 4) or (wide & ~inner).any():
        return None, dict(**report, reason='unbounded')
    if (wide & lock).any():
        return None, dict(**report, reason='protected')
    core = region(threshold, solid)
    ground, _ = _nearest(src, core)
    band = _inner_band(src, ground, core, inner & solid, 2)
    # A similar colour beyond a thin divider is a different island.
    _, parts = cv.connectedComponents((band < 255).astype('uint8'), connectivity=4)
    band[parts != parts[y,x]] = 255
    change = band < 255
    if (change & lock).any():
        return None, dict(**report, reason='protected-edge')
    hole = band < 128
    if not hole[y,x]:
        return None, dict(**report, reason='ambiguous-edge')
    ring = (cv.dilate(hole.astype('uint8'), np.ones((3,3),'uint8')) > 0) & ~hole
    lo, med = np.percentile(delta[ring], [25,50])
    report.update(tolerance=threshold, pixels=int(hole.sum()), edge25=round(float(lo),2),
                  edge50=round(float(med),2), enclosed=bool(solid[ring].all()))
    return band, report


def ownership(rgb, front, samples, *, points=(), protect=None, limit=32, gradient=False):
    """Return separate suggested and explicitly selected masks.

    points are integer [x,y] in crop coordinates, located in sealed,
    opaque regions of front. A protect stroke vetoes the entire touching
    island. Existing partial coverage is retained. Newly uncovered
    unblended samples can seed cutout.lift. This does not label which of
    several possible background materials the operator meant. gradient
    compares successive pixels instead of comparing only to the point.
    It affects only the explicit prompts, never the automatic proposals.
    """
    src, alpha = _rgb(rgb, front)
    trusted = _alpha(samples, alpha.shape)
    lock = np.zeros_like(alpha, bool) if protect is None else _alpha(protect, alpha.shape) > 0
    if (not isinstance(points, (list,tuple)) or type(limit) is not int or not 0 <= limit <= 128
            or type(gradient) is not bool
            or np.any((trusted != 0) & (trusted != 255)) or not trusted.any()
            or np.any((alpha > 0) & (trusted != 0)) or not alpha.any()):
        raise ValueError('need a separate binary donor map, a foreground and a valid search limit')
    h,w = alpha.shape
    selected, suggested = alpha.copy(), alpha.copy()
    done, suggestions = [], []
    for xy in points:
        if (not isinstance(xy,(list,tuple)) or len(xy) != 2 or any(type(v) is not int for v in xy)
                or not (0 <= xy[0] < w and 0 <= xy[1] < h)
                or alpha[xy[1],xy[0]] != 255 or lock[xy[1],xy[0]]):
            raise ValueError('opening point must be in the unprotected, solid part of the rough mask')
        patch, info = _trace(src, alpha, tuple(xy), lock, gradient)
        if patch is not None:
            selected = np.minimum(selected, patch)
            info['reason'] = 'selected'
        done.append(info)

    if limit:
        sy,sx = np.where(trusted == 255)
        palette = src[sy,sx].astype(np.int16)
        for x,y in _centres(src, alpha == 255)[:limit]:
            if suggested[y,x] < 128 or lock[y,x]:
                continue
            same = np.abs(palette-src[y,x]).max(1) <= 14
            fraction = float(same.mean())
            if fraction < .02:
                continue
            theta = np.arctan2(sy[same]-y, sx[same]-x)
            sectors = len(np.unique(np.rint(theta * 6 / np.pi) % 12))
            if fraction < .2 and sectors < 8:
                continue
            patch, info = _trace(src, alpha, (x,y), lock)
            if (patch is None or not info['enclosed'] or info['escape'] < 22 or
                    info['pixels'] < 8 or info['edge25'] < 18 or info['edge50'] < 40):
                continue
            suggested = np.minimum(suggested, patch)
            suggestions.append(dict(**info, palette=round(fraction,4), sectors=sectors))

    anchors = np.where((alpha > 0) & (selected == 0), 255, trusted).astype('uint8')
    return dict(selected=selected, samples=anchors, proposal=suggested,
                points=done, suggestions=suggestions)
