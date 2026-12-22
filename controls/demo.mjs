import { Guide, HZ, capsuleContact } from './guide.mjs';
import { correctPatch } from './patch.mjs';
import { bodyAt } from './motion.mjs';
import { calibrate, Tracker } from './tracking.mjs';
import { level, Speech } from './speech.mjs';

// Move two identical guides through the same obstacle, resolving contact on one.
const gestures = [
  { times: [0, 0.5, 0.7, 1.2], axes: { shift: 0.8, turn: -0.6 } },
  { times: [0.1, 0.6, 0.75, 1.25], axes: { left: 0.5, breath: 0.9 } },
];
const rest = Array.from({ length: 5 }, (_, y) => [0, y, 0]);
const obstacle = { a: [0.5, 2, 0.1], b: [0.5, 3, 0.1], radius: 0.2 };
const radius = 0.05;
const free = new Guide(rest, { radius });
const guarded = new Guide(rest, { radius });
let freeDepth = 0, guardedDepth = 0, maxStretch = 0, finalTip = 0;
for (let tick = 1; tick <= 3 * HZ; ++tick) {
  const { shift } = bodyAt(tick / HZ, gestures);
  const goal = rest.map(([x, y, z]) => [x + shift, y, z]);
  const { points } = free.step(goal);
  const result = guarded.step(goal, [obstacle]);
  for (let i = 1; i < points.length; ++i) {
    const hit = capsuleContact(points[i - 1], points[i], obstacle, radius);
    freeDepth = Math.max(freeDepth, hit?.depth ?? 0);
  }
  guardedDepth = Math.max(guardedDepth, result.penetration);
  maxStretch = Math.max(maxStretch, result.stretch);
  finalTip = result.points.at(-1)[0];
}

// A separate, planar example. Anchors lie inside a strip of four triangles.
const vertices = [[0,0], [1,0], [2,0], [0,1], [1,1], [2,1]];
const { before, after, shift, gain } = correctPatch({
  rest: vertices, vertices, triangles: [[0,1,3], [1,4,3], [1,2,4], [2,5,4]],
  guide: [[0.5,0.25], [1.5,0.25]], capsule: { a: [1,0.5], b: [1,0.8], radius: 0.45 },
  support: 2, limit: 0.5,
});

// Feed a calibrated aperture to the host. A cue temporarily takes control.
const tracker = new Tracker(calibrate({ center: [9,10,10,10,11], high: [89,90,90,90,91] }));
const speech = new Speech();
const cue = { open: level([-600,600,-600,600], 1000), width: -0.75 };
const frames = [
  [0, 90], [40, null, cue], [100, null], [160, null], [280, null], [300, 90, cue, true], [320, 90],
].map(([ms, input, request, blocked]) => {
  const { value, status } = tracker.step(ms, input);
  const base = { open: value, width: 0, press: 0 };
  const result = speech.step(ms, base, request, blocked);
  return { ms, tracking: status, base: value, speech: result.status, open: result.frame.open };
});

console.log(JSON.stringify({
  bodyAtPeak: bodyAt(0.6, gestures),
  guide: { freeDepth, guardedDepth, maxStretch, finalTip },
  patch: { before, after, shift, gain },
  frames,
}, null, 2));
