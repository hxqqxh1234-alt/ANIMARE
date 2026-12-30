"""Local depth evidence from a visible part map. Labels need no depth ordering."""
from collections import defaultdict
import cv2 as cv
import numpy as np


def _vote(labels, xy, ring):
    x, y = np.rint(xy + ring).astype(int).T
    h, w = labels.shape
    if x.min() < 0 or y.min() < 0 or x.max() >= w or y.max() >= h:
        return None
    arcs = labels[y, x]
    # Three *connected* sectors. A narrow crossing produces four switches,
    # even when the same label occurs on both sides of the upper strand.
    if np.count_nonzero(arcs != np.roll(arcs, 1)) != 3:
        return None
    ids, n = np.unique(arcs, return_counts=True)
    if len(ids) != 3:
        return None
    order = np.argsort(-n)
    a, b, c = n[order] * (360.0 / len(ring))
    if c < 22 or not 150 <= a <= 211 or a - b < 23:
        return None
    front = int(ids[order[0]])
    if front == 0:
        return None
    return front, tuple(sorted(int(i) for i in ids if i and i != front))


def infer_order(labels, *, radius=7):
    """Inspect T junctions in a single integer ownership map, background = 0.

    radius is in pixels (larger than edge jitter, smaller than the local
    piece). Predictions concern these contacts only. Suppress opposed
    edges and cycles from the global suggestions; retain their locations.
    """
    lab = np.asarray(labels)
    if (lab.ndim != 2 or min(lab.shape) < 2 or lab.dtype.kind not in 'ui' or
            lab.min() < 0 or type(radius) is not int or not 3 <= radius <= max(lab.shape)):
        raise ValueError('expected nonnegative integer part IDs and local radius >= 3')
    a, b, c, d = lab[:-1, :-1], lab[1:, :-1], lab[:-1, 1:], lab[1:, 1:]
    third = ((a != b) & (c != a) & (c != b)) | ((a != b) & (d != a) & (d != b))
    third |= (a == b) & (c != a) & (d != a) & (c != d)
    # Centre a cluster of adjacent 2x2 seeds at their shared pixel corners.
    _, _, _, centers = cv.connectedComponentsWithStats(third.astype('uint8'), connectivity=8)
    t = np.arange(96) * (np.pi / 48)
    rings = [np.column_stack([np.cos(t), np.sin(t)]) * (r * radius)
             for r in (.72, 1., 1.4)]
    sites, support = [], defaultdict(list)
    for xy in centers[1:] + .5:
        votes = [v for r in rings if (v := _vote(lab, xy, r)) is not None]
        site = dict(xy=xy.tolist(), votes=len(votes), front=None, behind=[])
        if len(votes) >= 2 and len(set(votes)) == 1:
            front, behind = votes[0]
            site.update(front=front, behind=list(behind))
            for back in behind:
                support[front, back].append(len(sites))
        sites.append(site)

    out = defaultdict(set)
    for a, b in support:
        out[a].add(b)

    def loop(front, back):
        todo, seen = [back], set()
        while todo:
            v = todo.pop()
            if v == front:
                return True
            if v not in seen:
                seen.add(v)
                todo.extend(out.get(v, ()))
        return False

    edges, conflicts = [], []
    for (a, b), hits in sorted(support.items()):
        row = dict(front=a, behind=b, sites=hits)
        conflict = loop(a, b)
        if not conflict:
            # Digitisation can yield several seeds at a single corner.
            points = np.array([sites[i]['xy'] for i in hits])
            row['repeated'] = bool(np.ptp(points,axis=0).max() >= 2*radius)
        (conflicts if conflict else edges).append(row)
    return dict(sites=sites, edges=edges, conflicts=conflicts)


def _bracket(line, through, span, width):
    """Return pixels between two runs on rows, with no intervening air."""
    x = np.arange(line.shape[1],dtype=np.int32)[None,:]
    def run(a):
        n = x - np.maximum.accumulate(np.where(a, -1, x), axis=1)
        return n >= width
    start, end = run(line), run(line[:,::-1])[:,::-1]
    left = np.maximum.accumulate(np.where(through, -1, x),axis=1)
    right = np.minimum.accumulate(np.where(through, line.shape[1], x)[:,::-1],axis=1)[:,::-1]
    y = np.arange(line.shape[0])[:,None]
    return (through & (left >= 0) & (right < line.shape[1]) & (right-left-1 <= span)
            & start[y,left] & end[y,np.minimum(right,line.shape[1]-1)])


def infer_support(visible, cover, *, reach, stop=None, width=2):
    """Locate interrupted surfaces and one-ended uncertainties before filling.

    visible and cover are disjoint visible ownership masks, boolean. Reach
    is a local one-sided search distance in pixels, not a licence to expand
    the drawing. Never cross known openings, explicit stops or other IDs.
    The inferred shape is a suggestion; its topology is not identifiable
    when two disconnected silhouettes can give the same view.
    """
    v, c = np.asarray(visible), np.asarray(cover)
    block = np.zeros_like(v) if stop is None else np.asarray(stop)
    if (v.ndim != 2 or not v.size or any(a.shape != v.shape or a.dtype != np.bool_ for a in (v,c,block))
            or np.any(v & c) or not v.any() or type(width) is not int or width < 1
            or type(reach) is not int or not 1 <= reach <= max(v.shape)):
        raise ValueError('expected disjoint visible parts and a positive local reach')
    through = c & ~block
    ink = v & ~block
    # Shear scanlines on the pixel lattice, without interpolating across holes.
    count = _bracket(ink,through,2*reach,width).astype('uint8')
    count += _bracket(ink.T,through.T,2*reach,width).T
    safe = (cv.erode((ink | through).astype('uint8'),
                     cv.getStructuringElement(cv.MORPH_CROSS,(3,3)),
                     borderType=cv.BORDER_CONSTANT,borderValue=0) != 0)
    for transposed in (False,True):
        piece = ink.T if transposed else ink
        allowed = (through & safe).T if transposed else (through & safe)
        rows,cols = piece.shape
        slopes = (.5, -.5) if transposed else (.5, -.5, 1., -1.)
        # Bound auxiliary memory on thin or very long crops.
        for slope in slopes:
            offset = np.rint(slope*np.arange(cols)).astype(np.int32)
            offset -= offset.min()
            # Periodic row indexing would join opposite edges. Use a single
            # blocked row as a guard between scanlines when they wrap.
            y = (np.arange(rows)[:,None]+offset) % (rows+1)
            x = np.arange(cols)[None,:]
            diag = np.zeros((rows+1,cols), bool)
            holes = np.zeros_like(diag)
            diag[y,x] = piece
            holes[y,x] = allowed
            hits = _bracket(diag,holes,int(2*reach/np.hypot(1,slope)),width)[y,x]
            count += hits.T if transposed else hits
    touching = cv.dilate(ink.astype('uint8'), cv.getStructuringElement(cv.MORPH_CROSS,(3,3))) != 0
    seed = (touching & through).astype('uint8')
    if seed.any():
        near = cv.distanceTransform(1-seed,cv.DIST_L2,5) < reach
        _, labels = cv.connectedComponents((near & through).astype('uint8'),connectivity=4)
        near = np.isin(labels,np.unique(labels[seed!=0]))
    else:
        near = np.zeros_like(v)
    return dict(axes=count, bridge=(count>0) & near, review=(count==0) & near)
