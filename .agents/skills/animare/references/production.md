# From one supplied illustration to a reviewable build

## Intake and camera

Run from the checkout. In PowerShell, set `$image` to the exact file the user provided and choose a fresh case name.

```powershell
$tool = '.agents/skills/animare/scripts'
$case = 'private/portrait'
python -B "$tool/flow.py" doctor
python -B "$tool/flow.py" intake $case $image
```

The intake command retains the original bytes, pixel dimensions, EXIF orientation and SHA-256. Inspect the drawing. Record the front reference, crop, actual transparency, lighting, expression and what each border cuts off. Work in one unmirrored canvas with the origin at upper left. Write down scale, translation and any orientation correction. For extra views, align stable garment features before fitting head landmarks. A hidden landmark is missing evidence.

For planned production checks, add `--production` at intake and keep the per-version parts and motion plans described in [the motion guide](../../../../docs/motion.md). To bind a common movement plan across revisions, supply `--split-plan PLAN` at intake. Choose the workflow before creating the case. The commands above keep the earlier workflow available.

## Separate and check the artwork

Keep static work in a new directory such as `private/portrait/layers/`. Follow [the layer guide](../../../../docs/layers.md) or [中文说明](../../../../docs/layers.zh-CN.md). Before refining a mask, document the relative movement at each risky boundary. Identify the mark that travels, the surface revealed behind it, any true opening and colours that must stay out. Use the requested framing and movement range. A single illustration may leave multiple plausible answers.

Run `python -B -m turnrig.split_review plan PLAN` on the planned actions. Preserve the rough cut, the state before painting and the revised layers. Export ordinary RGBA crops in the original draw order. Compare both versions under one plan with `python -B -m turnrig.split_review check PLAN SOURCE CURRENT_LAYOUT NEW_OUTPUT --map CURRENT_MAP --before OLD_LAYOUT --before-map OLD_MAP`. Omit the two previous-version arguments on the first pass.

Inspect the full neutral difference, both signs of each action, removal, combinations and return. Check a strand's root, its free segment and the order at every crossing separately. Keep unsupported areas for manual completion. Correct violated claims and record unresolved observations. Small changes can be left to the user once the intended motion and backing are sound. Fresh output folders preserve earlier evidence.

The static `layout.json` and the rig `layout.json` have different schemas. Preserve the static review separately. If the user requested a rig, carry the chosen cuts, original crop positions, motion roles and clipping decisions into the rig recipe, then test actual playback. The build command does not run static review automatically.

## Author the image-specific recipe

Create `v01/source` inside the case. Keep the drawing-specific masks, code, landmarks and choices there. [Beacon](../../../../beacon.py) is a runnable format reference. Do not trace its geometry onto a person. No supplied program infers a complete character design.

1. Decide which pieces must separate when the subject looks sideways, blinks, talks and returns. Use the supplied pixels and authorized tools. Distinguish the back mass, loose ends, scalp roots, ear, front locks, face, whites, irises, lids, mouth, neck, shoulders and fixed costume anchors where visible. Complete hidden overlap only where the planned motion exposes it. Record invented areas. Recompose at rest on light and dark backgrounds, inspect gaps and premature alpha cuts. Compare the face at a matched viewing size.
2. Write `layout.json` in `psd2live-layout` version 1. Give it a name, a pixel `canvas` with width and height, and `layers` in back-to-front order. Each layer needs a unique `id` and `name`, `tags`, integer `rect` (left, top, width, height) and `image` (local PNG path, width, height). Retain alpha and match both dimensions. Never include unrelated files in a bundle.
3. Build a `turnrig.model.Plan` with meaningful parameter ranges, defaults and key grids. In `warp` the rectangle is (x, y, width, height) in design units, the resolution counts cells, and the transform returns the destination point. Every combination of named keys is required, including neutral. Write parents before children that share the same parent. Keep skull, jaw, gaze and hair roots related, taper movement through the neck to the collar. Give loose tips room to move. Use explicit foreground occlusion and check both yaw signs. For appropriate subjects see [ear and neck tests](../../../../tests/test_cervical.py), [hair attachments](../../../../tests/test_scalp.py) and [intermediate poses](../../../../turnlab.py).
4. Use `turnrig.model.write_json` for `poses.json` and `*.motion3.json`. A test clip from `turnrig.motion.motion(rows, fps, plan.spec["parameters"])` needs one final endpoint sample. Give every row the same channels. Avoid driving a real physics output twice. Save a group manifest such as `{"Trial":[{"File":"Trial.motion3.json","FadeInTime":0,"FadeOutTime":0}]}` beside the clip. Keep tracking maps separate from authored animation.

For a production case, include `source/parts.json`. Review the registered stack, contact estimates, material revealed by motion and any fine strokes important at display size. Run `flow.py qc CASE VERSION --out EVIDENCE` before the build and again on the frozen input if it changed. Save evidence outside the source, input and build folders. A missing measurement remains unknown.

## Build and inspect

```powershell
$v = "$case/v01"
python -B -m turnrig check "$v/source/layout.json" "$v/source/poses.json"
python -B -m turnrig freeze "$v/source/layout.json" "$v/source/poses.json" "$v/input" --motions "$v/source/motions.json"
python -B "$tool/flow.py" build $case v01
python -B "$tool/flow.py" check $case --version v01
```

Stop on the first nonzero exit and preserve the failed attempt. Omit `--motions` for a still-only build. Optional `--profile` depends on matching model, motion, expression and icon references. `--placement` pins an atlas, `--bleed` extends edge colors under fully transparent pixels and needs Node with pngjs. Inspect the export reports for losses. Run [the declaration audit](../../../../inspection/README.md) on the exported model descriptor and its profile. Confirm each intended tracking output. A custom axis can animate correctly yet have no live input.

## Rehearse and present

Pass a pose file such as `{"front":{},"turn":{"ParamAngleX":10}}` using actual names and ranges. With only the editor installed, retain the verified project and report the missing native evidence. For the optional renderer and FFmpeg, see [build notes](../../../../docs/build.md).

```powershell
python -B "$tool/flow.py" render $case "$case/stills-v01" --version v01 --poses "$case/check.json" --size 1024
python -B "$tool/replay.py" $case "$case/playback-v01" Trial --version v01
```

Inspect the decoded movie and readbacks. Check face shape through the middle of a turn, eye closure and gaze, speech, ear attachment, hair intersections, shoulder movement, cropped borders and the return to rest. Assess lag after a stop before calling hair motion physical. Check programmatic, native and live-player behavior separately. Offer the original angle range first when side evidence is weak. Request a targeted view if an important occlusion remains ambiguous. Record the user's verdict and any scope limit. Use [revision](revision.md) for a new pass or to select a verified version.
