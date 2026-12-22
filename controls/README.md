# Motion and contact experiments

[简体中文](README.zh-CN.md) · [Project](../README.md)

How much can a moving guide avoid an obstacle? What happens when a tracking signal disappears while a speech cue owns the mouth? These small numerical experiments use generated points and signals. They run offline with Node.js alone. Tested on Node.js 24.22.0.

From the repository root, run

```sh
node controls/demo.mjs
node --test controls/test.mjs
```

The [demo](demo.mjs) prints JSON. The [tests](test.mjs) repeat it twice and check the results, including cases where a correction must be declined.

## Reading the results

| Experiment | What to compare | Result on the supplied inputs |
| --- | --- | --- |
| Five points, 360 ticks | Peak penetration of a capsule with contact off and on | 0.149673 and less than 0.000001 length units. Peak relative segment length error with contact on is about 0.0295%. |
| Four planar triangles | Guide penetration before and after a single correction | 0.200000 to 0.082872 units. A residual remains. The largest vertex shift is 0.182023 units. |
| Loss and handoff | Compare the host aperture `base` with the combined `open` | At 100 ms both tracking and speech are releasing. At 160 ms the mouth follows the current host value of 0.5. At 300 ms the host takes priority over a new cue. |

## Reusing the modules

- [Body motion](motion.mjs) samples `bodyAt(seconds, gestures)` at any time. Each gesture has `times: [start, peak, release, end]` in seconds and a partial `axes` object. Quintic ramps join the hold. Overlapping gestures add before clamping. Turn, tilt and shift span −1 to 1. Left and right shoulder lift and breath span 0 to 1.
- [Guide dynamics](guide.mjs) takes world-space `[x, y, z]` points. Construct `new Guide(rest, { radius })`, then call `step(goal, capsules)` once per 1/120 second. Supply the moving rest shape with the same point count and capsules shaped as `{ a, b, radius }`. The root follows the goal exactly. Other points respond to acceleration, damping, length constraints and contact. Read `penetration` and `stretch` after the last iteration. Recreate the guide to seek.
- [Planar correction](patch.mjs) takes `[x, y]` points and zero-based triangle triples. `correctPatch` binds guide anchors to rest triangles and measures them on the supplied vertices. The influence radius `support` uses rest coordinates. The displacement cap `limit` uses current coordinates. A trial must reduce maximum penetration and keep each signed area within 20% of its input value. If no trial succeeds, the original vertices are returned. Always start from the host's current mesh.
- [Tracking](tracking.mjs) uses one `new Tracker(calibrate(samples))` per scalar channel. Provide at least five observations each for `center` and `high`, plus `low` for a signed channel. The dead band uses the 95th percentile of absolute deviations at rest. Call `step(ms, raw, confidence)` even on loss, passing `null` for missing data. By default confidence below 0.5 triggers a 60 ms hold followed by a 200 ms return to zero. Output is in [0, 1] or [−1, 1].
- [Speech](speech.mjs) accepts `step(ms, base, cue, blocked)` on a `new Speech()` instance. Pass a fresh host frame with `open`, optionally both `width` and `press`. Mix shapes with `mix: [{ weight, open, width }]` or give absolute `open` and `width`. Width spans −1 to 1. Other magnitudes span 0 to 1. A `close` amount reduces aperture and can add pressure. A pause targets zero. A null cue blends back to the current host over 120 ms from the last cue. Set `blocked` to true for immediate host control. `level` computes a clipped RMS ratio from signed 16-bit PCM and a positive reference. Shape information comes from the caller.

Both stateful signal adapters expect strictly increasing, nonnegative **milliseconds**. Call `reset()` before replay or switching sources.

## Limits

Contact is discrete. Fast motion can cross an obstacle between ticks, and an obstacle through the pinned root can leave penetration. A planar area check cannot establish global non-overlap. The two contact examples are separate experiments. These results cover synthetic data only. Rendering, live capture, speech recognition, real rig integration and perceived motion quality are outside these checks.
