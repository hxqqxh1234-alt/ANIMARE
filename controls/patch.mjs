import { capsuleContact } from './guide.mjs';

const area = (a, b, c) => (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0]);
const pair = p => Array.isArray(p) && p.length === 2 && [...p].every(Number.isFinite);

function bind(rest, triangles, p) {
  for (const indices of triangles) {
    const [a, b, c] = indices.map(i => rest[i]);
    const det = area(a, b, c);
    const weights = [area(p, b, c) / det, area(a, p, c) / det, area(a, b, p) / det];
    if (Math.min(...weights) < -1e-9) continue;
    return vertices => [0, 1].map(k =>
      indices.reduce((sum, index, j) => sum + vertices[index][k] * weights[j], 0));
  }
  throw new RangeError('Guide anchor outside the rest mesh');
}

// A single planar correction, evaluated against the input mesh each frame.
// Coordinates in rest, vertices, guide and capsule are [x,y] pairs.
export function correctPatch({ rest, vertices, triangles, guide, capsule, radius = 0, support, limit }) {
  if (![rest, vertices, guide].every(ps => Array.isArray(ps) && [...ps].every(pair)) ||
      rest.length !== vertices.length || guide.length < 2 || !pair(capsule?.a) || !pair(capsule.b) ||
      !Number.isFinite(support) || support <= 0 || !Number.isFinite(limit) || limit < 0 ||
      !Array.isArray(triangles) || !triangles.length) throw new RangeError('Invalid patch');
  const areas = Array.from(triangles, ids => {
    if (!Array.isArray(ids) || ids.length !== 3 ||
        ![...ids].every(i => Number.isInteger(i) && i >= 0 && i < rest.length)) {
      throw new RangeError('Invalid triangle');
    }
    const original = area(...ids.map(i => rest[i]));
    const current = area(...ids.map(i => vertices[i]));
    if (!(current / original > 0) || !original) throw new RangeError('Degenerate or flipped triangle');
    return current;
  });
  const bindings = guide.map(p => bind(rest, triangles, p));
  const cap = { a: [...capsule.a, 0], b: [...capsule.b, 0], radius: capsule.radius };
  function measure(mesh) {
    const points = bindings.map(sample => [...sample(mesh), 0]);
    const hits = [];
    let peak = 0;
    for (let i = 1; i < points.length; ++i) {
      const hit = capsuleContact(points[i - 1], points[i], cap, radius);
      if (hit) {
        hits.push({ ...hit, i });
        peak = Math.max(peak, hit.depth);
      }
    }
    return { hits, peak };
  }
  const { hits, peak: before } = measure(vertices);
  const unchanged = { vertices, before, after: before, shift: 0, gain: 0 };
  if (!before || !limit) return unchanged;

  // Spread segment corrections in rest space so shared vertices move only once.
  const delta = rest.map(() => [0, 0]);
  for (const { i, t, depth, normal } of hits) {
    const [x, y] = guide[i].map((v, k) => (1-t) * guide[i - 1][k] + t * v);
    for (const [j, [px, py]] of rest.entries()) {
      const r2 = ((px - x) / support) ** 2 + ((py - y) / support) ** 2;
      const weight = depth * Math.max(0, 1 - r2) ** 3;
      delta[j][0] += normal[0] * weight;
      delta[j][1] += normal[1] * weight;
    }
  }
  const peak = delta.reduce((m, d) => Math.max(m, Math.hypot(...d)), 0);
  if (!peak) return unchanged;
  const scale = limit * Math.tanh(Math.min(peak, before) / limit) / peak;
  for (let gain = 1; gain >= 1/32; gain /= 2) {
    const candidate = vertices.map((p, i) => p.map((v, k) => v + delta[i][k] * scale * gain));
    const safe = triangles.every((ids, i) =>
      Math.abs(area(...ids.map(j => candidate[j])) / areas[i] - 1) <= 0.2);
    if (!safe) continue;
    const after = measure(candidate).peak;
    if (after < before) return { vertices: candidate, before, after, shift: peak * scale * gain, gain };
  }
  return unchanged;
}
