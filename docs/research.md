# What a perfect composite can hide

[Home](../README.md) · [简体中文](research.zh-CN.md) · [Run the layer checks](layers.md) · [Earlier experiments](cases.md)

**Research notes · December 23–30, 2026**

A buckle hides a gold stripe. When the buckle moves, should the stripe travel with it, stay on the cloth or stop at the metal? The resting image alone can support all three answers. The first useful test is to move the buckle while keeping the cloth fixed.

[![The same buckle at rest and two versions of the stripe after a shift.](split.svg)](layers.md)

## What you can reproduce

The [four-layer fixture](../tools/split_example.py) draws the cloth, a shadow, the buckle and a stud. A carries a continuous stripe under the buckle. B erases a 26 × 6 patch of that stripe and changes one red-channel value behind the stud. Both composites still match the source.

| Test | Difference between A and B | What it reveals |
| --- | ---: | --- |
| At rest | 0 px | Both versions reproduce the visible drawing. |
| Buckle and shadow move by (+14, +8) | 60 px | A 10 × 6 section of the erased stripe becomes visible. |
| Reverse the shift | 36 px | The opposite edge exposes a different part of the same patch. |
| Remove buckle and shadow | 156 px | All 26 × 6 pixels become visible. |
| Move only the stud by (+8, −4) | 1 px | At a 320 × 200 viewing size, the peak channel difference is 0.5 on a 0–255 scale. |

All counts use the 640 × 400 source grid. Each version returns to its own resting image exactly. The two separate examples of a broken stripe and a tiny colour change explain why a reviewer needs both full resolution and the intended viewing size. [Tests for these numbers](../tests/test_layer_examples.py) run without an editor or a character.

The [ribbon example](../tools/strand_example.py) separates three decisions a single layer name can obscure. A strip of green travels with the orange piece. The rigid root slips off its clasp in 4 of 6 separating poses. Changing only the drawing order leaves the resting image intact and changes 3 of 12 tested states. The colour cue, attachment test and order test answer different questions.

## What the local studies found

These are aggregate measurements from private working files. The public fixtures demonstrate the methods. Repeating the measurements below would require the original images, reference layers and saved revisions. A pixel can contribute to more than one action. The counts measure specific errors under the stated tests and do not rate overall art quality.

### When does a directional fill help?

We hid known colours in **288 non-overlapping windows from three drawings**, in two sets of 144. The missing shape was supplied. For each requested pixel we measured the largest absolute RGB channel error against the held-out colour, then averaged over 216,194 pixels.

| Method | Mean error, 0–255 |
| --- | ---: |
| Local OpenCV Navier–Stokes fill, radius 3 | 14.48 |
| [Directional transfer](../turnrig/material.py) with four-neighbour propagation as a fallback | 8.96 |

The directional method improved 268 windows and worsened 20. The pooled mean fell by 38.1%. We reran both methods against the saved inputs for this update. Their requested pixels matched the saved outputs in all 288 windows. This experiment supplies the missing shape and known source colours. It cannot tell you where to cut a new illustration or what an entirely hidden design looks like.

### Can a second cut be worse even when it matches at rest?

Yes. Two independent passes used the same flattened drawing. The layered reference was withheld until each pass was frozen. We could remove the same 23 groups in all three stacks. For each group we measured where removal changed the reference by more than one level and exposed an opaque backing (alpha ≥ 250). We used the largest absolute difference across premultiplied RGB and alpha, then weighted groups equally.

The second pass moved closer to the reference in **4 groups and farther away in 19**. Mean error rose from 21.92 to 26.05. The makers and their procedures changed together, so the comparison cannot isolate either effect. A reference drawing gives one verifiable interpretation of hidden surfaces. Other interpretations can still work.

### Where should a reviewer look first?

We replayed seven revision pairs with 149 action groups, 298 signed translations and 149 removals. All 149 groups returned exactly to rest. A separate comparison across six of those pairs asked how much **new error** a single 64 × 64 inspection window could capture. For each direction with any added error, we divided the added error inside the window by the total added error, then averaged those fractions.

| Revision pair | Directions with added error | High-contrast backing | Largest motion change anywhere | Largest change where coverage fell |
| --- | ---: | ---: | ---: | ---: |
| First finishing pass | 21 / 46 | 38.22% | 64.53% | 73.71% |
| Second finishing pass | 29 / 46 | 52.24% | 77.42% | 78.93% |
| Final selection | 3 / 46 | 15.25% | 61.04% | 59.59% |

The table shows three of the six comparisons. The released-area window led in five pairs. The full-field window led in the last row, where only three directions had extra error. The [review board](layers.md#report) keeps both views. A cue locates a change. It cannot choose the better drawing.

### What changed after separating the motion groups?

In a separate targeted revision we reassigned which strands moved together, separated pieces that needed different drawing depths and repaired the backing. We had already seen the reference discrepancies. We repeated 34 matched independent actions in both directions on exactly the same samples.

| Error on newly visible reference areas | Before | After |
| --- | ---: | ---: |
| Missing backing, 186,456 opaque samples | 5,308 | 216 |
| Unwanted material, 126,623 transparent samples | 49,040 | 5,505 |
| Mean maximum channel error on opaque samples | 36.33 | 24.87 |

We counted only positions the moving reference piece had visibly affected and then vacated completely. Missing means reference alpha ≥ 250 and candidate alpha < 128. Unwanted means reference alpha 0 and candidate alpha ≥ 128. The mean uses premultiplied RGB and alpha, weighted by samples. **Two groups developed new gaps** despite the lower total. Untested switches, the entire outer contour, mesh deformation and physics remain outside this comparison.

## What this changes after rigging

These findings come from separate local prototypes. The public layer tools stop at image-space checks.

| Question | Evidence | Practical consequence |
| --- | --- | --- |
| Will a better head shape transfer? | A three-view head model reduced mean midpoint landmark error from 6.324 to 3.739 px on the development drawing. With the model frozen, the mean rose from 4.546 to 6.038 px on a second drawing. Each comparison used 15 landmarks per side against linear interpolation. | Keep a simple baseline. In [Studio](../studio/README.md) we can pin a material point and compare the same oblique pose to separate translation from changes in shape and occlusion. |
| Can the hair tip pass while the lock looks still? | Rechecking 17 motion trials on the same build with extra shoulder-level samples raised nine insufficient-swing warnings. The original sampling plan had raised none. | Check the visible middle and tip separately after a small turn stops. Review at normal speed before choosing a revision. |
| Why can a sleeve stay raised after an interruption? | Four gestures interrupted at three times yielded 48 ordered transitions including repeats. The first build left residual motion in 18. After every clip wrote both shared controls, including neutral for the idle side, and the fade was adjusted, all 48 settled. No flipped triangles appeared in 1,248 sampled configurations. | Inspect every shared control on interruption and at the end. A clean geometric sweep alone cannot verify playback. |

The [next set of experiments](progress.md) covers turns, follow-through, gestures and expression control. Private rigs and recorded inputs stay local. The new examples run on synthetic inputs. We have not demonstrated automatic whole-character separation, independent reproduction on an unfamiliar machine or live tracking with these changes.
