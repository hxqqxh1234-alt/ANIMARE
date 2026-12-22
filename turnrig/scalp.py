"""Local attachment of rear hair to the skull, at keyform generation time."""
from __future__ import annotations

from math import ceil

from .articulation import SIDES, box, ease
from .model import minimum_area, positions


REAR = frozenset(('back_hair', 'nape', 'tail_R', 'tail_L', 'curl_R', 'curl_L'))


def contains(rect, point):
    x, y, w, h = rect
    return x <= point[0] <= x+w and y <= point[1] <= y+h


def weight(point, root, side, width, ear_width, height):
    # The outside has little room before it reaches the silhouette. On the
    # inside, spread compression over the distance back to the skull midline.
    u = (point[0]-root[0])*side
    radius = .43*width if u >= 0 else min(.78*ear_width, .23*width)
    v = abs(point[1]-root[1])/height
    return (1-ease((abs(u)/radius-.28)/.72)) * (1-ease((v-.30)/.98))


def subdivide(n, extent, spacing):
    # Keep every original knot, including the original rectangle's edges.
    return n*max(1, min(32//n, ceil(extent/(n*spacing))))


class Scalp:
    """Pair homologous *local* yaw cages below a common parent.

    Do not approximate the inverse of a different parent or a rotation.
    An unresolved hierarchy is left alone and exposed in skipped.
    """
    def __init__(self, ears, layout, yaw, rear=None, *, scale=1.):
        self.yaw = yaw
        self.bound = {}
        self.skipped = {}
        layers = layout['layers']
        names = [l['name'] for l in layers]
        self.rear = set(rear) if rear is not None else {
            l['name'] for l in layers if l['name'] in REAR or 'rear_hair' in l.get('tags', ())
        }
        self.roots = {}
        for key in SIDES:
            rect = box(layout, key)
            if not rect:
                continue
            ear = ears.ear(key)
            pt = (ear.frame.cx-ear.side*ear.radius, ear.anchors[1][1])
            if not contains(rect, pt):
                continue
            supported = {k for k in names[:names.index(key)] if k in self.rear and box(layout, k)
                         and contains(box(layout, k), pt)}
            if supported:
                # The layout and landmark frame are canvas pixels. Plan cages
                # and their offsets are expressed in design units.
                point = (pt[0]/scale, pt[1]/scale)
                shape = (ear.side, ear.frame.width/scale, ear.width/scale, rect[3]/scale)
                self.roots[key] = (point, shape, supported)

    def bind(self, spec):
        if not self.roots:
            return
        controls = spec['controls']
        for i, cage in enumerate(controls):
            members = set(cage['layers'])
            if (cage['id'] in self.bound or not members <= self.rear or
                    cage['kind'] != 'warp' or self.yaw not in cage['forms'][0]['key']):
                continue
            ancestors = [c['id'] for c in controls[:i] if members.intersection(c['layers'])]
            if any(k in self.bound for k in ancestors):
                continue
            sources = []
            needed = 0
            for key, (pt, shape, supported) in self.roots.items():
                if not supported.intersection(members) or not contains(cage['rect'], pt):
                    continue
                needed += 1
                path = [c for c in controls if key in c['layers']]
                if any(node['id'] != parent for node, parent in zip(path, ancestors)):
                    self.skipped[cage['id']] = 'incompatible parents'
                    continue
                if len(path) <= len(ancestors):
                    continue
                orbit = path[len(ancestors)]
                if (orbit['kind'] != 'warp' or orbit['forms'][0]['key'].keys() != cage['forms'][0]['key'].keys()
                        or not contains(orbit['rect'], pt)):
                    self.skipped[cage['id']] = 'incompatible orbit'
                    continue
                sources.append((pt, shape, orbit))
            if sources and len(sources) == needed:
                self.bound[cage['id']] = couple(cage, sources, spec['parameters'])


def couple(cage, sources, params):
    # Interpolate both grids at the same rest anchor, in their shared parent
    # space. The pose of that parent and downstream hair physics occur once.
    import numpy as np
    from .headcheck import interpolate, warp

    forms = cage['forms']
    inputs = {k: np.array([f['key'][k] for f in forms]) for k in forms[0]['key']}
    old = np.array([f['offsets'] for f in forms])
    w, h = cage['rect'][2:]
    spacing = min(min(shape[2:]) for _, shape, _ in sources)/3
    cols = subdivide(cage['cols'], w, spacing)
    rows = subdivide(cage['rows'], h, spacing)
    grid = np.array(positions(cage['rect'], cols, rows))
    domain = np.broadcast_to(grid, (len(forms), *grid.shape))
    rest = warp(domain, cage, old)
    correction = np.zeros_like(rest)
    total = np.zeros(len(grid))
    for pt, shape, orbit in sources:
        anchor = np.broadcast_to(pt, (len(forms), 1, 2))
        target = warp(anchor, orbit, interpolate(orbit['forms'], 'offsets', params, inputs))
        offset = target-warp(anchor, cage, old)
        weights = np.array([weight(p, pt, *shape) for p in grid])
        total += weights
        correction += weights[:, None]*offset
    correction /= np.maximum(total, 1.)[:, None]
    neutral = next(i for i, f in enumerate(forms)
                   if all(params[k]['default'] == v for k, v in f['key'].items()))
    correction -= correction[neutral].copy()
    if np.max(np.abs(correction)) < 1.e-6:
        return 0.
    # One gain for the entire grid preserves continuity and the response
    # around zero. Keep a margin for interpolation between authored poses.
    gain = 1.
    while gain >= 1/16:
        points = rest + gain*correction
        if all(minimum_area(pts, cols, rows) > .10*w*h/(cols*rows) for pts in points):
            cage.update(cols=cols, rows=rows)
            for f, offsets in zip(forms, np.round(points-grid, 5)):
                f['offsets'] = offsets.tolist()
            return gain
        gain *= .5
    return 0.
