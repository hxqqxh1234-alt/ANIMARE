"""Resample an authored TurnRig XY warp. Use only a donor supplied by the maker."""
import numpy as np


def transfer(control, *, layers, rect, source_anchor, target_anchor, scale, grid=None):
    """Return a new TurnRig warp and the count of nodes clamped to the donor boundary.

    All coordinates are in the respective plan's design units. scale maps donor
    lengths to target lengths. The caller owns layer assignment and parent order.
    """
    if isinstance(layers, str):
        raise ValueError("pass a sequence of layer names")
    names = list(layers)
    if not names or not all(isinstance(k, str) and k for k in names) or len(set(names)) != len(names):
        raise ValueError("expected distinct target layers")
    a, b, w, h = rect
    ox, oy = source_anchor
    cx, cy = target_anchor
    sx, sy = scale
    if not np.isfinite([a, b, w, h, ox, oy, cx, cy, sx, sy]).all() or min(w, h, sx, sy) <= 0:
        raise ValueError("check the target rectangle, anchors and positive axis scales")
    if control["kind"] != "warp" or not control["forms"]:
        raise ValueError("expected a warp with keyforms")
    left, top, width, height = control["rect"]
    m, n = control["cols"], control["rows"]
    if (not np.isfinite(control["rect"]).all() or min(width, height) <= 0 or
            not all(type(v) is int and v > 0 for v in (m, n))):
        raise ValueError("invalid donor grid")
    cols, rows = (max(m, 10), max(n, 10)) if grid is None else grid
    if not all(type(v) is int and v > 0 for v in (cols, rows)):
        raise ValueError("grid requires positive integer subdivision counts")
    y, x = np.mgrid[0:rows + 1, 0:cols + 1]
    x = ((a + x*w/cols - cx)/sx + ox - left)*m/width
    y = ((b + y*h/rows - cy)/sy + oy - top)*n/height
    outside = int(np.count_nonzero((x < 0) | (x > m) | (y < 0) | (y > n)))
    x, y = np.clip(x, 0, m), np.clip(y, 0, n)
    ix, iy = np.minimum(x.astype(int), m-1), np.minimum(y.astype(int), n-1)
    dx, dy = (x-ix)[..., None], (y-iy)[..., None]
    forms = []
    for form in control["forms"]:
        field = np.asarray(form["offsets"], dtype=float)
        if field.shape != ((n+1)*(m+1), 2) or not np.isfinite(field).all():
            raise ValueError("invalid donor offsets")
        field = field.reshape(n+1, m+1, 2)
        values = sum(field[iy+j, ix+i]*wx*wy for i, wx in enumerate((1-dx, dx))
                     for j, wy in enumerate((1-dy, dy)))
        offsets = (values*[sx, sy]).reshape(-1, 2).round(5).tolist()
        forms.append({"key": form["key"].copy(), "offsets": offsets})
    return dict(kind="warp", id=control["id"], layers=names, rect=list(rect),
                cols=cols, rows=rows, forms=forms), outside
