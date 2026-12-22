import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { capsuleContact, Guide, HZ } from './guide.mjs';
import { bodyAt } from './motion.mjs';
import { correctPatch } from './patch.mjs';
import { calibrate, Tracker } from './tracking.mjs';
import { articulate, level, Speech } from './speech.mjs';

const near = (x, y, epsilon = 1e-12) => assert.ok(Math.abs(x - y) <= epsilon, [x, y].join(' vs '));
const origin = [0, 0, 0];

test('capsule distance covers interior, end, parallel, degenerate and tangent cases', () => {
  const end = [2, 0, 0];
  const cap = { a: [0.5, -1, 0.25], b: [0.5, 1, 0.25], radius: 0.3 };
  const hit = capsuleContact(origin, end, cap, 0.05);
  near(hit.t, 0.25);
  near(hit.depth, 0.1);
  assert.deepEqual(hit.normal, [0, 0, -1]);
  const parallel = { a: [1, 1, 0], b: [3, 1, 0], radius: 1 };
  assert.equal(capsuleContact(origin, end, parallel), null);
  near(capsuleContact(origin, end, parallel, 0.5).depth, 0.5);
  const p = [2.5, 0, 0];
  const sphere = { a: p, b: p, radius: 1 };
  assert.equal(capsuleContact(origin, end, sphere).t, 1);
  near(capsuleContact(p, p, sphere).depth, 1);
  near(Math.hypot(...capsuleContact(p, p, sphere).normal), 1);
  assert.throws(() => capsuleContact(origin, end, cap, -1), RangeError);
});

test('guide pins its root, lags a translation and settles without mutating the input', () => {
  const rest = [origin, [0, 1, 0], [0, 2, 0]];
  const goal = rest.map(([, y]) => [0.2, y, 0]);
  const guide = new Guide(rest);
  const first = guide.step(goal);
  assert.deepEqual(first.points[0], goal[0]);
  assert.ok(first.points[2][0] < 0.1);
  first.points[0][0] = 99;
  assert.equal(goal[0][0], 0.2);
  for (let i = 0; i < HZ * 2; ++i) guide.step(goal);
  const settled = guide.step(goal);
  near(settled.points[2][0], 0.2, 1e-8);
  near(settled.stretch, 0);
  assert.throws(() => guide.step([origin, origin]), RangeError);
  assert.throws(() => guide.step([origin, origin, origin]), RangeError);
  assert.throws(() => new Guide([origin, origin]), RangeError);
  assert.throws(() => new Guide(rest, { iterations: 0 }), RangeError);
});

test('an impossible root contact is reported rather than moving the pin', () => {
  const rest = [origin, [0, 1, 0]];
  const result = new Guide(rest).step(rest, [{ a: origin, b: origin, radius: 0.2 }]);
  assert.deepEqual(result.points, rest);
  near(result.penetration, 0.2);
});

function strip() {
  const rest = [[0,0], [1,0], [2,0], [0,1], [1,1], [2,1]];
  return { rest, vertices: rest.map(([x, y]) => [x + 3, y]),
    triangles: [[0,1,3], [1,4,3], [1,2,4], [2,5,4]],
    guide: [[0.5,0.25], [1.5,0.25]], capsule: { a: [4,0.5], b: [4,0.8], radius: 0.6 },
    support: 1, limit: 0.5 };
}

test('planar contact follows material anchors and backs off unsafe triangle area changes', () => {
  const input = strip();
  const result = correctPatch(input);
  near(result.before, 0.35);
  assert.ok(result.after < result.before && result.after > 0);
  near(result.gain, 0.5);
  assert.ok(result.shift <= input.limit);
  assert.deepEqual(input, strip());
  for (const ids of input.triangles) {
    const [[a,b], [c,d], [e,f]] = ids.map(i => result.vertices[i]);
    const twiceArea = (c-a)*(f-b) - (d-b)*(e-a);
    assert.ok(twiceArea >= 0.8 && twiceArea <= 1.2);
  }
  near(correctPatch({ ...input, vertices: result.vertices, limit: 0 }).before, result.after);
});

test('no contact, disabled or ineffective corrections preserve the mesh', () => {
  const input = strip();
  for (const options of [{ limit: 0 }, { support: 0.05 }, { vertices: input.rest }]) {
    const frame = { ...input, ...options };
    const result = correctPatch(frame);
    assert.equal(result.vertices, frame.vertices);
    assert.equal(result.after, result.before);
    assert.equal(result.shift, 0);
  }
  assert.throws(() => correctPatch({ ...input, guide: [[0,0], [3,0]] }), RangeError);
  assert.throws(() => correctPatch({ ...input, triangles: [[0,0,0]] }), RangeError);
  input.vertices[0] = [5, 2];
  assert.throws(() => correctPatch(input), RangeError);
});

test('body gestures have finite support, independent shoulders and bounded overlap', () => {
  const move = { times: [1, 2, 3, 4], axes: { shift: -0.8, left: 1 } };
  for (const t of [-1, 1, 4, 10]) assert.deepEqual(bodyAt(t, [move]), bodyAt(0, []));
  near(bodyAt(1.5, [move]).left, 0.5);
  near(bodyAt(3.5, [move]).left, 0.5);
  const pose = bodyAt(2, [move, move]);
  assert.deepEqual(pose, { turn: 0, tilt: 0, shift: -1, left: 1, right: 0, breath: 0 });
  assert.throws(() => bodyAt(2, [{ ...move, axes: { head: 1 } }]), RangeError);
  assert.throws(() => bodyAt(2, [{ ...move, times: [0,0,1,2] }]), RangeError);
});

const samples = { low: [-10,-9,-10,-11,-10], center: [0,0,-1,1,20], high: [9,10,10,11,100] };
test('calibration resists isolated outliers and rejects unusable travel', () => {
  const profile = calibrate(samples);
  assert.deepEqual(profile, { low: -10, center: 0, high: 10, dead: 1.25 });
  for (const [raw, expected] of [[1, 0], [-1, 0], [-20, -1], [10, 1], [5.625, 0.5]]) {
    near(new Tracker(profile).step(0, raw).value, expected);
  }
  const oneSided = calibrate({ center: samples.center, high: samples.high });
  near(new Tracker(oneSided).step(0, -20).value, 0);
  assert.throws(() => calibrate({ ...samples, high: [1,1,1,1,1] }), RangeError);
  assert.throws(() => calibrate({ ...samples, low: [0,0,0,0,0] }), RangeError);
  assert.throws(() => calibrate({ ...samples, center: [0,0] }), RangeError);
});

test('loss holds, releases and resumes without replaying stale values', () => {
  const t = new Tracker(calibrate(samples));
  assert.deepEqual(t.step(0, -10), { value: -1, status: 'tracked' });
  assert.deepEqual(t.step(60, 10, 0.1), { value: -1, status: 'hold' });
  assert.deepEqual(t.step(160, null), { value: -0.5, status: 'release' });
  assert.deepEqual(t.step(260, NaN), { value: 0, status: 'rest' });
  const resume = t.step(280, 10);
  assert.ok(resume.value > 0 && resume.value < 1);
  assert.throws(() => t.step(280, 0), RangeError);
  t.reset();
  assert.deepEqual(t.step(0, null), { value: 0, status: 'rest' });
});

test('cue proportions, closure, pause and signed PCM levels are independent', () => {
  const mix = [{ weight: 0.25, open: 1, width: 1 }, { weight: 0.75, open: 0.5, width: -1 }];
  assert.deepEqual(articulate({ mix }), { open: 0.625, width: -0.5, press: 0 });
  assert.deepEqual(articulate({ mix, close: 1 }), { open: 0, width: 0, press: 1 });
  assert.deepEqual(articulate({ mix, pause: true }), { open: 0, width: 0, press: 0 });
  assert.deepEqual(articulate({ mix, open: 0.25 }), { open: 0.25, width: -0.5, press: 0 });
  near(level([-3, 3], 6), 0.5);
  near(level([-32768], 1), 1);
  assert.throws(() => level([32768], 1), RangeError);
  assert.throws(() => articulate({ open: Infinity }), RangeError);
  assert.throws(() => articulate({ spread: 0 }), TypeError);
});

test('speech yields to live host ownership and writes optional axes only as a pair', () => {
  const voice = new Speech();
  const base = { open: 0, width: 0.25, turn: 0.75 };
  const cue = { open: 1, width: -1 };
  assert.deepEqual(voice.step(0, base, cue).frame, { ...base, open: 1 });
  const changed = { ...base, open: 0.5 };
  near(voice.step(60, changed).frame.open, 0.75);
  assert.equal(voice.step(120, changed).frame, changed);
  voice.reset();
  const full = { ...base, press: 0 };
  assert.equal(voice.step(0, full, cue).frame.width, -1);
  assert.equal(voice.step(10, full, cue, true).frame, full);
  assert.equal(voice.step(20, full).status, 'idle');
  assert.throws(() => voice.step(20, full), RangeError);
  assert.equal(full.width, 0.25);
});

test('offline replay is deterministic and measures both gains and residuals', () => {
  const file = fileURLToPath(new URL('./demo.mjs', import.meta.url));
  const run = () => execFileSync(process.execPath, [file], { encoding: 'utf8', windowsHide: true });
  const first = run();
  assert.equal(first, run());
  const { guide, patch, frames } = JSON.parse(first);
  assert.ok(guide.freeDepth > 0.14 && guide.guardedDepth < 1e-7);
  assert.ok(guide.maxStretch < 0.001);
  near(guide.finalTip, 0, 1e-8);
  near(patch.before, 0.2);
  near(patch.after, 0.082872082, 1e-7);
  assert.deepEqual(frames.map(f => f.speech), ['idle','speech','release','idle','idle','host','idle']);
  assert.equal(frames.at(-2).open, frames.at(-2).base);
});
