"""Character-specific registration and optional interior corrections in TurnRig design units."""
import numpy as np

from turnrig.model import positions, require


def footprint(donor, *, source_anchor, target_anchor, scale, alpha, origin, units, marks):
    """Where j4.transfer can sample without clamping. Source alpha in cropped image pixels.

    origin and marks are on the original canvas (not a square render). anchors and the
    returned designBox use plan coordinates. This is support, not a quality grade.
    """
    alpha = np.asarray(alpha, dtype=float)
    sx, sy = scale
    left, top, width, height = donor["rect"]
    x, y = origin
    require(alpha.ndim == 2 and np.isfinite(alpha).all() and alpha.min(initial=0) >= 0
            and alpha.sum() > 0, "expected nonempty, non-negative paint weights")
    require(np.isfinite([x, y, units, sx, sy, left, top, width, height, *target_anchor, *source_anchor]).all()
            and min(units, sx, sy, width, height) > 0, "invalid registration")
    lo = target_anchor + (np.array([left, top]) - source_anchor) * scale
    hi = lo + np.array([width, height]) * scale
    u, v = (np.arange(alpha.shape[1])+x+.5)/units, (np.arange(alpha.shape[0])+y+.5)/units
    inside = alpha[np.ix_((lo[1] <= v) & (v <= hi[1]), (lo[0] <= u) & (u <= hi[0]))].sum()
    gaps = {}
    for name, point in marks.items():
        p = np.asarray(point, dtype=float)
        require(p.shape == (2,) and np.isfinite(p).all(), "expected a canvas point")
        gaps[name] = (np.clip(p, lo*units, hi*units)-p).tolist()
    return dict(designBox=[*lo.tolist(), *hi.tolist()], outsideFraction=float(1-inside/alpha.sum()),
                toSupportPx=gaps)


def interior(warp, bands):
    """Return an additive Nx2 field for one key, never mutate its input.

    Each row is (y, left, landmark, right, dx, dy) in the same local design space.
    Use zero displacements at the two ends. The correction vanishes outside the strip.
    The caller chooses the sign and residual for this key after accounting for parents.
    """
    rows = np.asarray(bands, dtype=float)
    require(warp["kind"] == "warp" and rows.ndim == 2 and rows.shape[1] == 6 and len(rows) >= 3
            and np.isfinite(rows).all() and np.all(np.diff(rows[:, 0]) > 0)
            and np.all(np.diff(rows[:, 1:4], axis=1) > 0) and not rows[[0, -1], 4:].any(),
            "use ordered y, L<M<R and zero end rows on a warp")
    x, y = np.asarray(positions(warp["rect"], warp["cols"], warp["rows"])).T
    def ease(t):
        t = np.clip(t, 0., 1.)
        return t*t*(3.-2.*t)
    i = np.clip(np.searchsorted(rows[:, 0], y)-1, 0, len(rows)-2)
    a, b = rows[i], rows[i+1]
    t = ease((y-a[:, 0])/(b[:, 0]-a[:, 0]))
    sample = a+(b-a)*t[:, None]
    l, m, r = sample[:, 1:4].T
    weight = ease(np.minimum((x-l)/(m-l), (r-x)/(r-m)))
    return sample[:, 4:]*weight[:, None]
