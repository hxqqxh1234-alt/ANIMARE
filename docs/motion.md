# From cut layers to motion review

[简体中文](motion.zh-CN.md) · [Project home](../README.md) · [Research notes](progress.md) · [Offline Studio](../studio/README.md) · [Tool setup](build.md)

For a quick look, open `studio/index.html`. The checks below are for makers. Work from the repository root with Python 3.10 and fresh output paths. The examples can share `private/`. If the Studio guide already created `private/signal`, continue with the check.

## Checks without an editor

```sh
python -m pip install -r requirements.txt
python -B -m tools.signal_example private/signal
python -B .agents/skills/animare/scripts/flow.py qc private/signal/case v01 --out private/signal/case/review
python -B -m tools.part_example private/pin
python -B -m turnrig.layercheck private/pin/layout.json private/pin/poses.json private/pin/parts.json --regions private/pin/proof/regions.json --report private/pin/checked.json --sheets private/pin/check-sheets
python -B .agents/skills/animare/scripts/check_contacts.py tests/data/clasp.json
python -B -m turnrig.mesh_opening
```

- [Signal](../tools/signal_example.py) draws an instrument on eight layers. Compare the plans in `case/v01/source` and the frozen `input` with the registered image, composite, difference, strokes and parts in `case/review`. The `scope` field in `report.json` lists the checks actually run. This example has no independent reference for the hidden paint.
- In the [mount example](../tools/part_example.py), the stud follows its carrier while a line behind it stays with the base. Inspect `checked.json` and the sheets. Estimate relative travel with a [contact sketch](../.agents/skills/animare/references/parts-plan.md) before cutting. After moving the part away, check gaps and overfill with the [layer procedure](layers.md).
- [Opening direction](../turnrig/mesh_opening.py) selects a real hole in the rest mesh and fixes the two ends of its longest chord. A scaled and translated hole and a tilted one both have area 5.12. Their direction changes are 0° and 30°. Supply corresponding vertices for every pose. Use a connected mesh with stable indices and no flips. A transparent patch painted on a solid mesh has no such boundary. Inspect display size and occlusion separately.

## Rebuild the two turns and the pendulum

Follow the [build guide](build.md) to configure a trusted `PSD2LIVE_EXE`, `ANIMARE_RENDERER` and FFmpeg. The full sequence below also needs a compatible, locally installed 64-bit Cubism Core library. Set `ANIMARE_CORE` to its absolute path. Load only trusted libraries. These external tools are distributed separately. Without Core, the `--design` path still needs the native renderer for frames and estimates material points from the authored field. The native sampler needs Core.

```sh
python -B -m tools.signal_example private/swing --elastic
python -B -m tools.signal_example private/rigid --elastic --flat
python -B .agents/skills/animare/scripts/flow.py build private/swing/case v01
python -B .agents/skills/animare/scripts/flow.py build private/rigid/case v01
python -B .agents/skills/animare/scripts/flow.py check private/swing/case --version v01 --reopen
python -B .agents/skills/animare/scripts/flow.py turn-qc private/swing/case v01 --out private/swing/case/turn
python -B .agents/skills/animare/scripts/flow.py turn-qc private/rigid/case v01 --out private/rigid/case/turn
python -B .agents/skills/animare/scripts/flow.py turn-qc private/swing/case v01 --design --out private/swing/case/design
python -B .agents/skills/animare/scripts/flow.py physics-qc private/swing/case v01 --out private/swing/case/physics
python -B .agents/skills/animare/scripts/replay.py private/swing/case private/swing/case/play Sweep --version v01 --fps 30 --frames 144 --size 600
python -B .agents/skills/animare/scripts/physics_pairs.py private/swing/case private/swing/case/play/playback.json private/swing/case/pairs --frames 10 36 51 72 --size 600
python -B studio/pack_turn.py private/rigid/case/v01 private/paired.html --against private/swing/case/v01 --study studio/signal-study.json
```

Open `private/paired.html` to compare the meshes of two separate builds. In `turn/report.json`, `deltaPP.band` measures the change in the middle mark's relative position along the section in percentage points. Review all 21 pose images, especially the diagonals and return. `review-required` still calls for visual judgment. Travel of one point alone cannot establish a convincing turn.

The six trials in `physics/report.json` cover both directions at 10%, 20% and 60% of the yaw range. Start with the middle and tip in `turn+`, then watch `play/motion.mp4`. Each pair in `pairs/frames` shares a solved pose. Only the named physical outputs return to neutral. Use `--mute` to narrow the reset. Downstream values stay as solved. This isolates a contribution in a single frame. Changes to timing need a new simulation. Signal has no torso, blink or gaze inputs, so its result is `limited`.

## Require checks on a new project

Plain `intake` and the existing Beacon path are still available. For a planned production, add `--production` to the `intake` command in the [authoring guide](../.agents/skills/animare/references/production.md). Define the motions and observation points first, then create a `v01/source` folder for the version. The tools rely on your labels. Replace the example coordinates with measurements of your own drawing.

| Stage | Evidence | How to use it |
| --- | --- | --- |
| Layers and mounts | `parts.json` plus `proof/regions.json`, `sketch.json`, `art-qc.json` and `strokes.json` where applicable | See [layercheck](../turnrig/layercheck.py) and [art_qc](../.agents/skills/animare/scripts/art_qc.py). `qc` prefers frozen layers. To bind independent layer actions across versions, also supply `--split-plan` at intake. |
| Recomposition | `report.json` and `review-template.json` in a fresh evidence directory | Fix blockers. For intentional changes and false alarms, retain the current fingerprint in `source/art-review.json`. Give each finding a decision of `intentional` or `false-positive`, a reason and a path to evidence inside the version. Repeat after changing inputs. |
| Turns and dynamics | `source/turn-qc.json`, `source/physics-qc.json`, original frames and measurements | [Turn checks](../.agents/skills/animare/scripts/turn_qc.py) track material sections, mounts, outlines and visibility. [Physics checks](../.agents/skills/animare/scripts/physics_qc.py) separate input, reversal, peaks and residuals. Declare omitted channels. An alternate `--plan` is for diagnosis. |
| Selection | `physics` and `turn` evidence directories directly under the case | For new versions requiring turn review, inspect frames and full-speed playback. Record turn, coverage, likeness and motion observations in `turn/review.json`. Only record `keep` after deciding to keep it. Add `--physics-qc CASE/physics --turn-qc CASE/turn` to `select`. This changes a local pointer. Record the user's verdict and live tests separately. |

[Mounts](../turnrig/attachment.py) carry parent motion. [Hair paths](../.agents/skills/animare/scripts/hair_paths.py) check the order of control definitions. When transferring controls, check anchors, units, clamped nodes and the rest pose using the [coverage and interior correction notes](../.agents/skills/animare/references/turn-qc.md). Supply your own authorized donor.

## Who writes each parameter?

In [body actions](../.agents/skills/animare/scripts/body_actions.py), `follow` preserves existing calibration. `presets` makes each mutually exclusive action write every channel in the set, returning idle sides to neutral. Check expressions, physics, tracking mappings and existing shortcuts. Reserve separate axes for gestures. Signal shares two flag axes across its actions. Try the Sweep needle track and the High preset separately.

[Offline speech cues](../turnrig/voice.py) require a take and five isolated references from the same speaker. Supply `A.wav`, `I.wav`, `U.wav`, `E.wav` and `O.wav` as 22,050 Hz mono PCM16 WAV files. Keep all inputs private.

```sh
python -B -m turnrig.voice private/take.wav private/vowels private/speech.motion3.json
```

At 30 samples per second this writes `ParamVoiceLevel` and five `ParamVowel*` channels for level and spectral affinity. It cannot recognize words or add lip controls to an unrigged drawing. `dual_aperture` extends a normalized 0–1 aperture warp to two inputs, preserving live control. Check silence, opening alone, smiling, speaking and resetting after a cut. The public tests use seeded, filtered noise. No recording is included.
