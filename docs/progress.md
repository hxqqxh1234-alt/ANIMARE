# When does a slide become a turn?

[简体中文](progress.zh-CN.md) · [Project home](../README.md) · [Try Studio](../studio/README.md) · [Reproduction commands](motion.md) · [Layer research](research.md)

**Research notes · December 23–30, 2026**. The first update since December 22 looked at a [line that breaks only after a clasp moves](layers.md). Here is the next problem. Every layer can move with the right parent and the whole drawing can still look like a sheet of paper sliding sideways.

## Two turns, one tick mark

[![The same up-right pose in Studio. The dial translates on the left. On the right the spacing contracts near the red ticks.](turn.jpg)](../studio/README.md)

Unzip the repository, open `studio/index.html` and choose **Try Signal → Turn**. Pick the top right pose. Compare both views, then press Space to alternate in place. Watch the rim, then the distance from the hub to the ticks on each side. Finally, **Isolate** a point on the pale dial. What remains when the overall translation disappears?

The screenshot shows an oblique source preview. For the measurements below we held pitch and roll at zero and built two versions from the [eight-layer instrument](../tools/signal_example.py). Track three fixed points across the dial. Project the middle point onto the line between the other two, with the left end at 0% and right at 100%. Translating all three by the same amount leaves this fraction unchanged.

| Positive yaw as a fraction of the one-sided range | A · translation, native mesh | B · local turn, native mesh | B · authored field |
| --- | ---: | ---: | ---: |
| 20% | < 0.001 | +1.093 | +1.137 |
| 50% | < 0.001 | +2.732 | +2.842 |
| 100% | < 0.001 | +5.459 | +5.685 |

The numbers are percentage point changes from rest on the `band` section. Column A bounds the absolute change. The authored field and the exported mesh differ, though both distinguish these two motions. To judge depth in a portrait, still check how the silhouette, occlusion, ear roots and parting work together.

## What keeps moving after the stop?

We added a two-segment cord and turned in both directions at 10%, 20% and 60% of range. An earlier one-segment experiment barely reversed after the stop and left residual offsets in some poses. We changed the input, segmentation and tuning together. This comparison cannot assign the improvement to a single change.

- At positive 20%, the middle and tip reached their first peaks at frames 56 and 61 in the 60 Hz recording, **5 frames or about 83 ms apart**. After subtracting root motion, the tip spanned about 4.16 px horizontally during the observation window. We applied the native solver readings to the authored field at a 1,000 px reference size.
- Separately, we replayed 144 frames of Sweep at 30 fps. At frames 10, 36, 51 and 72 we held every other input fixed and reset just the two physics outputs. At 600 × 600, the RGBA images differed at 2,216, 3,411, 3,115 and 1,363 pixels respectively. This shows the visual contribution of the outputs. Natural timing still needs a viewing at speed.
- None of the six tests had blockers. Signal has no torso, blink or gaze inputs, so the report says `limited`. Manual poses in Studio do not run the pendulum solver. See the [native replay and paired stills](motion.md).

## What the portrait experiments changed

These are anonymized observations from separate local experiments. Each applies to its own version and conditions. The artwork, rigs, recordings and character traces stay private. The public instrument cannot reproduce the numbers in this section.

**The mouth can travel the same distance while the crown tells a different story.** In one comparison the lower lip still travelled 78.79 source pixels to the right relative to the collar. The hair root travelled about 165 px relative to the midpoint of two ties, up from about 21. Disabling local corrections and whole-head motion in separate passes helps locate the mismatch. In another comparison, lighter jaw lines and deeper fringe shadows helped some details. With the labels hidden, no version consistently read as deeper at normal size.

**Similar parting angles can hide opposite motion.** On a single crown mesh we tracked the horizontal distance from a painted highlight to the parting as each side came nearer. The last column measures the cost in stretched regions by source triangle area.

| Treatment | Change in parting angle from left to right | Near-side spacing on left / right turns | Area stretched beyond 1.6× |
| --- | ---: | ---: | ---: |
| New controls off | 1.66° | +11.8% / +1.0% | 4.62% |
| Cross-section only | 30.25° | +14.7% / −1.8% | 21.42% |
| Move the whole lock | 29.20° | +16.7% / +11.9% | 13.34% |
| Stronger whole-lock motion | 37.55° | +23.6% / +17.6% | 23.69% |

One side still contracted with the cross-section alone. Moving the whole lock opened both sides. More strength stretched a larger share of the strokes. A ribbon loop raised a similar question. The far opening's fixed chord went from about +0.2° to +22.6°, yet its effective width differed by only half a screen pixel at the usual side-by-side size. The outer span differed by about 24 pixels. Start with the outer edge, then use the [opening check](../turnrig/mesh_opening.py) to explain it.

**Active segments can cancel.** During continuous light turns at 1.375 Hz, three weighted components had amplitudes of approximately 2.48, 3.28 and 1.20 at the driving frequency. Adding them frame by frame before measuring amplitude gave only 0.09 in parameter units. The phases opposed each other. In a separate repeat of 17 motions, adding shoulder-level contours revealed nine low-travel warnings across five motions. Measuring the tips alone missed them.

**A lid can hide the iris without flattening it.** With physics off and head pose fixed, one iris mesh went from 108.05 units tall when open to 58.89 at half blink. Separating the main shapes preserved nearly the full mesh height at half blink while the lids exposed only a slit. Another experiment used the same 220 frames of tracking commands with four expressions. Separating expression and aperture reduced maximum absolute mouth-opening error from 0.48 to 0.000110 and eye-opening error from 0.90 to 0.000143. The [five-vowel experiment](../turnrig/voice.py) uses offline references. Live tracking needs separate testing.

**An action can finish cleanly and still get stuck when interrupted.** Four actions switched in every order, including repeats, at three interruption times. Initially 18 of 48 cases left a residual pose. Writing all shared axes in each clip, making idle sides neutral and retuning fades brought all 48 back to rest. In a separate shoulder test, a 21.73 px lift at rest added zero displacement at the sampled head vertices and opposite shoulder mark. Combined with a strong turn, five pixels on the other side still differed by more than 12 channel levels. Check the image as well as the tracked points.

## What you can try

- The [workbench and two ferry routes](../studio/README.md) run offline. We kept the [clip viewer](studio.html) for earlier footage.
- The [motion guide](motion.md) covers contacts, mounts, recomposition, turns, dynamics, gestures and speech. Native checks need separately installed tools.
- The [layer experiments](research.md) and [earlier cases](cases.md) retain their original test conditions. These checks were repeated locally. An independent user completing the entire process from unfamiliar artwork on another machine remains untested.
