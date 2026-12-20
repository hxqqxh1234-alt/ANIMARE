"""Local fitting and regression checks for small, normalized 2-D control grids."""
from dataclasses import dataclass
from math import cos, fsum, hypot, isfinite, sin
from typing import Iterable, Sequence

Point = tuple[float, float]
Row = tuple[tuple[int, float], ...]


def _point(p: Point) -> None:
    if len(p) != 2 or not all(map(isfinite, p)):
        raise ValueError("expected a finite pair")


@dataclass(frozen=True)
class Grid:
    """Cell counts. Row-major nodes run from (0,0) to (1,1)."""
    nx: int
    ny: int

    def __post_init__(self):
        if any(type(n) is not int or n < 1 for n in (self.nx, self.ny)):
            raise ValueError("positive integer cell counts required")

    @property
    def size(self) -> int:
        return (self.nx + 1) * (self.ny + 1)

    def nodes(self) -> tuple[Point, ...]:
        return tuple((i / self.nx, j / self.ny)
                     for j in range(self.ny + 1) for i in range(self.nx + 1))

    def stencil(self, p: Point) -> Row:
        _point(p)
        if any(t < 0 or t > 1 for t in p):
            raise ValueError("sample outside normalized domain")
        x, y = p[0] * self.nx, p[1] * self.ny
        i, j = min(int(x), self.nx - 1), min(int(y), self.ny - 1)
        stride = self.nx + 1
        return tuple((i + dx + stride * (j + dy), a * b)
                     for dy, b in enumerate((1 - (y - j), y - j))
                     for dx, a in enumerate((1 - (x - i), x - i)) if a * b)

    def through(self, child: "Grid", mount: Sequence[Point], p: Point) -> Row:
        """A point on a child driven by parent samples at the child nodes."""
        if len(mount) != child.size:
            raise ValueError("one parent attachment per child node")
        mixed = {}
        for local, portion in child.stencil(p):
            for parent, gain in self.stencil(mount[local]):
                mixed[parent] = mixed.get(parent, 0.0) + portion * gain
        return tuple(sorted(mixed.items()))

    def lines(self):
        stride = self.nx + 1
        for j in range(self.ny + 1):
            yield range(j * stride, (j + 1) * stride)
        for i in range(stride):
            yield range(i, self.size, stride)


def sample(nodes: Sequence[Point], row: Row) -> Point:
    if not row:
        raise ValueError("empty stencil")
    for i, w in row:
        if type(i) is not int or not 0 <= i < len(nodes) or not isfinite(w):
            raise ValueError("invalid stencil")
        _point(nodes[i])
    out = (fsum(nodes[i][0] * w for i, w in row),
           fsum(nodes[i][1] * w for i, w in row))
    _point(out)
    return out


@dataclass(frozen=True)
class Mark:
    row: Row
    delta: Point
    strength: float = 1.0


def _qr(system: list[list[float]], n: int) -> tuple[Point, ...]:
    """Givens QR on a small dense matrix with two right-hand sides."""
    for k in range(n):
        pivot = system[k]
        for below in system[k + 1:]:
            if below[k] == 0:
                continue
            scale = hypot(pivot[k], below[k])
            c, s = pivot[k] / scale, below[k] / scale
            pivot[k], below[k] = scale, 0.0
            for j in range(k + 1, n + 2):
                a, b = pivot[j], below[j]
                pivot[j], below[j] = c*a + s*b, c*b - s*a
        if not isfinite(pivot[k]) or pivot[k] == 0:
            raise ValueError("singular or overflowing system")
    result = []
    for axis in (n, n + 1):
        sol = [0.] * n
        for i in reversed(range(n)):
            row = system[i]
            tail = fsum(row[j]*sol[j] for j in range(i + 1, n))
            sol[i] = (row[axis] - tail) / row[i]
            if not isfinite(sol[i]):
                raise ValueError("non-finite fit")
        result.append(sol)
    return tuple(zip(*result))


def fit(grid: Grid, marks: Iterable[Mark], *, ridge: float = .012,
        slope: float = .045, bend: float = .14) -> tuple[Point, ...]:
    """Fit offsets. Each weight multiplies a residual before squaring."""
    if ridge <= 0 or any(v < 0 or not isfinite(v) for v in (ridge, slope, bend)):
        raise ValueError("positive ridge and nonnegative finite penalties required")
    n = grid.size
    system = []

    def append(terms, gain, target=(0., 0.)):
        row = [0.] * n
        for index, weight in terms:
            if type(index) is not int or not 0 <= index < n or not isfinite(weight):
                raise ValueError("invalid coefficient")
            row[index] += gain * weight
        row.extend(gain * d for d in target)
        if not all(map(isfinite, row)):
            raise ValueError("overflow")
        system.append(row)

    for mark in marks:
        _point(mark.delta)
        if not mark.row or not isfinite(mark.strength) or mark.strength <= 0:
            raise ValueError("invalid observation")
        append(mark.row, mark.strength, mark.delta)
    if not system:
        raise ValueError("no observations")
    for i in range(n):
        append([(i, 1.)], ridge)
    for line in grid.lines():
        for length, coeffs, gain in ((2, (-1, 1), slope), (3, (1, -2, 1), bend)):
            if gain:
                for start in range(len(line) - length + 1):
                    append(zip(line[start:start+length], coeffs), gain)
    return _qr(system, n)


def middle_weight(yaw: float, pitch: float, side: int) -> float:
    """Normalized axes. Zero at center, opposite side, extremes and full pitch."""
    if side not in (-1, 1) or not (-1 <= yaw <= 1 and -1 <= pitch <= 1):
        raise ValueError("invalid normalized pose")
    t = max(0., side * yaw)
    return (4*t*(1-t))**2 * (1-pitch*pitch)**2


def move(nodes: Sequence[Point], offsets: Sequence[Point], gain: float) -> tuple[Point, ...]:
    if not isfinite(gain):
        raise ValueError("invalid gain")
    result = []
    for (x, y), (dx, dy) in zip(nodes, offsets, strict=True):
        p = (x + gain*dx, y + gain*dy)
        _point(p)
        result.append(p)
    return tuple(result)


@dataclass(frozen=True)
class Minimum:
    ratio: float
    t: float
    cell: tuple[int, int]
    corner: int


def weakest(grid: Grid, start: Sequence[Point], end: Sequence[Point]) -> Minimum:
    """Minimum signed corner area / rest area over linear node interpolation."""
    if len(start) != grid.size or len(end) != grid.size:
        raise ValueError("grid size mismatch")
    for p in (*start, *end):
        _point(p)

    def minus(p, q):
        return p[0] - q[0], p[1] - q[1]

    def cross(p, q):
        return p[0]*q[1] - p[1]*q[0]

    best = Minimum(float("inf"), 0., (0, 0), 0)
    stride = grid.nx + 1
    for j in range(grid.ny):
        for i in range(grid.nx):
            k = i + j*stride
            corners = (k, k+1, k+1+stride, k+stride)
            for s, root in enumerate(corners):
                u, v = corners[(s+1) % 4], corners[s-1]
                a = minus(start[u], start[root])
                b = minus(start[v], start[root])
                last_a = minus(end[u], end[root])
                last_b = minus(end[v], end[root])
                da, db = minus(last_a, a), minus(last_b, b)
                c1 = cross(da, b) + cross(a, db)
                c2 = cross(da, db)
                if not isfinite(c1) or not isfinite(c2):
                    raise ValueError("non-finite area coefficients")
                # Evaluate endpoint edges directly. Re-expanding the polynomial
                # at t=1 can turn a flat cell into a small positive value.
                candidates = [(0., a, b), (1., last_a, last_b)]
                if c2 > 0 and -2*c2 < c1 < 0:
                    t = -.5*c1/c2
                    at = (a[0]+t*da[0], a[1]+t*da[1])
                    bt = (b[0]+t*db[0], b[1]+t*db[1])
                    candidates.append((t, at, bt))
                for t, edge_a, edge_b in candidates:
                    ratio = cross(edge_a, edge_b) * grid.nx * grid.ny
                    if not isfinite(ratio):
                        raise ValueError("non-finite oriented area")
                    if ratio < best.ratio:
                        best = Minimum(ratio, t, (i, j), s)
    return best


def projected_support(section: Sequence[Point], radians: float, anchor: int):
    """Return the fixed point's projected x, the right contour x and its index."""
    if not isfinite(radians) or not 0 <= anchor < len(section):
        raise ValueError("invalid angle or anchor")
    for pair in section:
        _point(pair)
    xs = [x*cos(radians) + z*sin(radians) for x, z in section]
    outer = max(range(len(xs)), key=xs.__getitem__)
    return xs[anchor], xs[outer], outer
