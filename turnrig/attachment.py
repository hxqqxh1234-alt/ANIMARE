"""Move an ornament with a selected material point without inheriting local stretch."""
from __future__ import annotations

from itertools import product
import math
import numpy as np

from .headcheck import field, warp
from .model import require


def mount(plan, name, members, carrier, rect, pivot, *, follow=None, pose=None):
    """Create a sibling of one existing warp, in its parent's design units.

    Keep members out of the carrier's layer list. A common parent (including
    global roll) acts once on both. The carrier determines only the pivot's
    position. To omit a secondary axis set follow to the axes to retain. An
    optional pose(key) returns angle in degrees and two positive projected
    scales about that pivot, e.g. from an approved side view. Bind soft tails
    below the new mount. Run validate and inspect the full parent chain.
    """
    controls = plan.spec["controls"]
    params = plan.spec["parameters"]
    index = next((i for i, ctl in enumerate(controls) if ctl["id"] == carrier), None)
    require(index is not None and controls[index]["kind"] == "warp", "expected a carrier warp")
    support = controls[index]
    require(members and len(set(members)) == len(members) and not set(members) & set(support["layers"])
            and all(c["id"] != name for c in controls), "need distinct siblings and a new mount")
    def path(layer, end):
        return [c["id"] for c in controls[:end] if layer in c["layers"]]
    parent = path(support["layers"][0], index)
    require(all(path(layer, len(controls)) == parent for layer in members), "incompatible mount parents")
    origin = np.asarray(pivot, float)
    x, y, w, h = rect
    require(origin.shape == (2,) and 0 < w and 0 < h and x <= origin[0] <= x+w and y <= origin[1] <= y+h,
            "mount pivot outside its rectangle")
    axes = list(support["forms"][0]["key"])
    keep = list(follow) if follow is not None else axes
    require(keep and len(keep) == len(set(keep)) and set(keep) <= set(axes), "unknown or duplicate follow axis")
    forms = [f for f in support["forms"] if all(k in keep or v == params[k]["default"]
                                               for k, v in f["key"].items())]
    grid = {k: sorted({f["key"][k] for f in forms}) for k in keep}
    require(forms and math.prod(map(len, grid.values())) == len(forms), "incomplete carrier grid")
    centres = warp(np.broadcast_to(origin, (len(forms), 1, 2)), support,
                   np.asarray([f["offsets"] for f in forms]))[:, 0]
    table = {}
    for form, centre in zip(forms, centres):
        key = {k: form["key"][k] for k in keep}
        angle, sx, sy = (0., 1., 1.) if pose is None else pose(key.copy())
        require(np.isfinite([angle, sx, sy]).all() and sx > 0 and sy > 0, "invalid projected pose")
        a = math.radians(angle)
        c, s = math.cos(a), math.sin(a)
        matrix = np.array([[c*sx, -s*sy], [s*sx, c*sy]])
        table[tuple(key.values())] = centre, matrix

    def transform(x, y, **key):
        centre, matrix = table[tuple(key[k] for k in keep)]
        return (centre + matrix @ ([x, y]-origin)).tolist()
    plan.warp(name, members, rect, (2, 2), grid, transform)


def design_shape(spec, layer, points, axes):
    """Sample default and extrema of one to three axes, in canvas pixels.

    Uses the existing bilinear design evaluator. No coverage or visibility
    claims. Unsupported rotations and out-of-cage landmarks must be reported.
    """
    from .fidelity import shape_metrics
    params = spec["parameters"]
    require(1 <= len(axes) <= 3 and len(set(axes)) == len(axes)
            and set(axes) <= params.keys(), "unknown or duplicate shape axis")
    grid = [sorted({params[k][v] for v in ("min", "default", "max")}) for k in axes]
    rows = list(product(*grid))
    zero = rows.index(tuple(params[k]["default"] for k in axes))
    inputs = {k: np.asarray(values) for k, values in zip(axes, zip(*rows))}
    positions = field(spec, inputs, [layer])(layer, np.asarray(points)/spec["scale"])*spec["scale"]
    return [dict(key=dict(zip(axes, row)), **shape_metrics(positions[zero], position))
            for row, position in zip(rows, positions)]
