// All positions and capsule axes share a Cartesian coordinate system.
const add = (p, q, scale = 1) => p.map((x, i) => x + scale * q[i]);
const sub = (p, q) => add(p, q, -1);
const dot = (p, q) => p[0]*q[0] + p[1]*q[1] + p[2]*q[2];
const norm = p => Math.hypot(...p);
const cross = ([x, y, z], [a, b, c]) => [y*c-z*b, z*a-x*c, x*b-y*a];
const unit = x => Math.min(1, Math.max(0, x));
const point = p => Array.isArray(p) && p.length === 3 && [...p].every(Number.isFinite);
const radiusOK = x => Number.isFinite(x) && x >= 0;
const capsuleOK = c => point(c?.a) && point(c.b) && radiusOK(c.radius);

function contact(a, b, cap, radius) {
  const u = sub(b, a), v = sub(cap.b, cap.a), w = sub(cap.a, a);
  const uu = dot(u, u), vv = dot(v, v), uv = dot(u, v);
  const uw = dot(u, w), vw = dot(v, w);
  let distance = Infinity, difference, t;
  function consider(i, j) {
    const d = sub(add(a, u, i), add(cap.a, v, j));
    const length = norm(d);
    if (length < distance) {
      distance = length;
      difference = d;
      t = i;
    }
  }

  // The minimum is either in the interior or on one of four parameter edges.
  // Testing each edge also covers parallel axes and point capsules.
  consider(0, vv ? unit(-vw / vv) : 0);
  consider(1, vv ? unit((uv - vw) / vv) : 0);
  consider(uu ? unit(uw / uu) : 0, 0);
  consider(uu ? unit((uw + uv) / uu) : 0, 1);
  const axis = cross(u, v), det = dot(axis, axis);
  if (det > 0) {
    const i = dot(cross(w, v), axis) / det;
    const j = dot(cross(w, u), axis) / det;
    if (i > 0 && i < 1 && j > 0 && j < 1) consider(i, j);
  }
  const depth = radius + cap.radius - distance;
  if (depth <= 0) return null;
  // A coincident pair has no unique normal. Pick a deterministic perpendicular.
  let direction = distance > 0 ? difference : axis;
  if (!norm(direction)) {
    const tangent = uu ? u : v;
    direction = uu || vv
      ? cross(tangent, Math.abs(tangent[0]) > Math.abs(tangent[1]) ? [0, 1, 0] : [1, 0, 0])
      : [1, 0, 0];
  }
  const length = norm(direction);
  return { t, depth, normal: direction.map(x => x / length) };
}

export function capsuleContact(a, b, capsule, radius = 0) {
  if (!point(a) || !point(b) || !capsuleOK(capsule) || !radiusOK(radius)) {
    throw new RangeError('Expected finite 3D points and nonnegative radii');
  }
  return contact(a, b, capsule, radius);
}

function copyPoints(points, count) {
  if (!Array.isArray(points) || points.length !== count || count < 2) {
    throw new RangeError('Expected a fixed number of at least two points');
  }
  return Array.from(points, p => {
    if (!point(p)) throw new RangeError('Expected a finite 3D point');
    return [...p];
  });
}

export const HZ = 120;

export class Guide {
  #goal; #previousGoal; #offset; #previousOffset; #lengths;
  #drag; #spring; #inertia; #radius; #iterations;

  constructor(rest, { radius = 0, omega = 20, damping = 0.8, inertia = 1, iterations = 8 } = {}) {
    if (![radius, omega, damping, inertia].every(radiusOK) || omega <= 0 || omega > HZ ||
        inertia > 1 || !Number.isInteger(iterations) || iterations < 1 || iterations > 128) {
      throw new RangeError('Invalid guide settings');
    }
    this.#goal = this.#previousGoal = copyPoints(rest, rest?.length);
    this.#lengths = this.#goal.slice(1).map((p, i) => norm(sub(p, this.#goal[i])));
    if (this.#lengths.includes(0)) throw new RangeError('Zero-length rest segment');
    this.#offset = this.#previousOffset = this.#goal.map(() => [0, 0, 0]);
    this.#drag = Math.exp(-2 * damping * omega / HZ);
    this.#spring = (omega / HZ) ** 2;
    this.#inertia = inertia;
    this.#radius = radius;
    this.#iterations = iterations;
  }

  // One 1/120 s tick. The caller supplies the moving rest shape in world space.
  step(target, capsules = []) {
    const goal = copyPoints(target, this.#goal.length);
    if (goal.some((p, i) => i && !norm(sub(p, goal[i - 1])))) {
      throw new RangeError('Zero-length target segment');
    }
    if (!Array.isArray(capsules) || ![...capsules].every(capsuleOK)) {
      throw new RangeError('Invalid capsule list');
    }
    const points = goal.map((p, i) => {
      if (!i) return p;
      const d = this.#offset[i], velocity = sub(d, this.#previousOffset[i]);
      const acceleration = sub(sub(p, this.#goal[i]), sub(this.#goal[i], this.#previousGoal[i]));
      const predicted = add(add(p, d, 1 - this.#spring), velocity, this.#drag);
      return add(predicted, acceleration, -this.#inertia);
    });
    for (let k = 0; k < this.#iterations; ++k) {
      for (let i = points.length - 1; i > 0; --i) {
        const edge = sub(points[i], points[i - 1]);
        const direction = norm(edge) ? edge : sub(goal[i], goal[i - 1]);
        const correction = add(edge, direction, -this.#lengths[i - 1] / norm(direction));
        points[i] = add(points[i], correction, i === 1 ? -1 : -0.5);
        if (i > 1) points[i - 1] = add(points[i - 1], correction, 0.5);
      }
      for (let i = 1; i < points.length; ++i) {
        for (const cap of capsules) {
          const hit = contact(points[i - 1], points[i], cap, this.#radius);
          if (!hit) continue;
          const a = i === 1 ? 0 : 1 - hit.t, b = hit.t;
          if (a === 0 && b === 0) continue;
          // Bound the step for contacts arbitrarily close to the pinned root.
          const scale = Math.min(this.#lengths[i - 1], hit.depth / (a*a + b*b));
          if (a) points[i - 1] = add(points[i - 1], hit.normal, a * scale);
          points[i] = add(points[i], hit.normal, b * scale);
        }
      }
    }
    let penetration = 0, stretch = 0;
    for (let i = 1; i < points.length; ++i) {
      const a = points[i - 1], b = points[i];
      stretch = Math.max(stretch, Math.abs(norm(sub(b, a)) / this.#lengths[i - 1] - 1));
      for (const cap of capsules) {
        penetration = Math.max(penetration, contact(a, b, cap, this.#radius)?.depth ?? 0);
      }
    }
    const result = copyPoints(points, points.length);
    this.#previousOffset = this.#offset;
    this.#offset = points.map((p, i) => sub(p, goal[i]));
    this.#previousGoal = this.#goal;
    this.#goal = goal;
    return { points: result, penetration, stretch };
  }
}
