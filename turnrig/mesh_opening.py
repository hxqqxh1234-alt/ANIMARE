"""Follow a fixed chord and opening in a connected, planar triangulated part."""
from collections import Counter, defaultdict
import json

import cv2
import numpy as np

from .model import require


def _rings(triangles):
    edges = Counter(tuple(sorted((int(a),int(b)))) for tri in triangles
                    for a,b in zip(tri, np.roll(tri,1)))
    rim = defaultdict(set)
    neighbors = defaultdict(set)
    for (a,b), count in edges.items():
        require(a != b and count <= 2, 'Degenerate or non-manifold edge')
        neighbors[a].add(b)
        neighbors[b].add(a)
        if count == 1:
            rim[a].add(b)
            rim[b].add(a)
    visited, pending = set(), [next(iter(neighbors))]
    while pending:
        vertex = pending.pop()
        if vertex not in visited:
            visited.add(vertex)
            pending.extend(neighbors[vertex]-visited)
    require(len(visited) == len(neighbors), 'Use a single connected component')
    require(rim and all(len(ids)==2 for ids in rim.values()), 'Ambiguous mesh boundary')
    unseen = set(rim)
    while unseen:
        start = min(unseen)
        loop = [start]
        unseen.remove(start)
        while rim[loop[-1]] & unseen:
            vertex = min(rim[loop[-1]] & unseen)
            loop.append(vertex)
            unseen.remove(vertex)
        require(len(loop) >= 3 and start in rim[loop[-1]], 'Incomplete ring')
        yield np.asarray(loop)


def _area(vertices):
    x,y = (vertices-vertices.mean(0)).T
    return float(.5*(x @ np.roll(y,-1) - y @ np.roll(x,-1)))


def _triangles(vertices, faces):
    a,b,c = vertices[faces].transpose(1,0,2)
    u,v = b-a, c-a
    return .5*(u[:,0]*v[:,1] - u[:,1]*v[:,0])


class Opening:
    """Identify one actual hole at rest. Supply corresponding vertices in every pose.

    Coordinates use a common 2-D scale with y down. A positive angle runs
    clockwise. The mesh must encode the hole, not just carry a transparent texture.
    """
    def __init__(self, rest, triangles, seed):
        v = np.asarray(rest, dtype=float)
        t = np.asarray(triangles)
        seed = np.asarray(seed, dtype=float)
        require(v.ndim == 2 and v.shape[1] == 2 and np.isfinite(v).all(), 'Expected finite 2-D vertices')
        require(seed.shape == (2,) and np.isfinite(seed).all(), 'Use a point strictly inside the gap')
        require(t.ndim == 2 and t.shape[1] == 3 and len(t) and np.issubdtype(t.dtype,np.integer)
                and t.min() >= 0 and t.max() < len(v), 'Expected triangle indices into rest')
        self.shape = v.shape
        self.faces = t.copy()
        self.sign = np.sign(_triangles(v,t))
        require(np.all(self.sign != 0), 'Degenerate rest triangle')
        self.rings = list(_rings(t))
        self.outer = max(range(len(self.rings)), key=lambda j: abs(_area(v[self.rings[j]])))
        hits = [i for i,r in enumerate(self.rings) if i!=self.outer and
                cv2.pointPolygonTest(v[r].astype('float32'), tuple(seed.tolist()), False) > 0]
        require(len(hits)==1, 'Choose a seed strictly inside one mesh hole')
        self.hole = hits[0]
        indices = self.rings[self.hole]
        points = v[indices]
        # Pick endpoints once. Re-fitting a longest axis per pose can jump between features.
        best = -1
        for i,p in enumerate(points[:-1]):
            distances = np.square(points[i+1:]-p).sum(axis=1)
            k = int(distances.argmax())
            if distances[k] > best:
                best = distances[k]
                ends = [int(indices[i]), int(indices[i+1+k])]
        require(best > 0, 'Zero-length chord')
        self.ends = sorted(ends, key=lambda k:tuple(v[k]))
        self.direction = v[self.ends[1]]-v[self.ends[0]]
        self.rest = self.measure(v)

    def measure(self, vertices):
        v = np.asarray(vertices, dtype=float)
        require(v.shape == self.shape and np.isfinite(v).all(), 'Expected corresponding vertices')
        triangles = _triangles(v, self.faces)
        require(np.all(triangles*self.sign>0), 'Collapsed or flipped triangle')
        areas = [abs(_area(v[r])) for r in self.rings]
        filled = areas[self.outer] - sum(a for i,a in enumerate(areas) if i != self.outer)
        require(filled > 0 and areas[self.hole] > 0 and np.isclose(filled, np.abs(triangles).sum()),
                'Invalid area partition')
        d = v[self.ends[1]]-v[self.ends[0]]
        length = float(np.linalg.norm(d))
        require(length > 0, 'Collapsed chord')
        u = self.direction
        angle = np.rad2deg(np.arctan2(u[0]*d[1]-u[1]*d[0], u @ d))
        return dict(gapArea=areas[self.hole], chord=length, areaOverChord=areas[self.hole]/length,
                    deltaDegrees=float(angle), materialArea=filled,
                    outerSpanX=float(np.ptp(v[self.rings[self.outer],0])))


def demo():
    """Two poses with equal area loss. Only the second changes the chord direction."""
    points = np.array([[-6,-3],[6,-3],[6,3],[-6,3],[-4,0],[0,-1],[4,0],[0,1]],float)
    triangles = [[0,1,5],[1,2,6],[2,3,7],[3,0,4],[0,5,4],[1,6,5],[2,7,6],[3,4,7]]
    gap = Opening(points, triangles, [0,0])
    scaled = .8*points
    a = np.deg2rad(30)
    turn = np.array([[np.cos(a),-np.sin(a)],[np.sin(a),np.cos(a)]])
    return dict(rest=gap.rest, smaller=gap.measure(scaled+[20,4]),
                tilted=gap.measure(scaled @ turn.T+[20,4]))


if __name__ == '__main__':
    print(json.dumps(demo(),indent=2))
