# Build, inspect and recover

[Home](../README.md) · [简体中文](build.zh-CN.md) · [Case evidence](cases.md)

Start with the [Beacon instrument](../beacon.py). It is a four-layer drawing made from simple shapes. A moving light and its pointer share one cage. A larger cage lifts the whole instrument. A successful run should move the pointer without separating it from the light. No supplied illustration, account, camera or tracking data is needed.

For the eight-layer Signal instrument, start with [Studio](../studio/README.md) and the [motion guide](motion.md). The four-layer Beacon project below exercises the earlier workflow.

## 1. Check the portable input

The examples use PowerShell from the repository root. Use a **new** case directory for each run. Tested with 64-bit Python 3.10.11 on Windows. The [requirements](../requirements.txt) pin Pillow, NumPy and OpenCV. The original Turn Lab, inspection and dialogue examples run on the standard library alone.

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
$tool = '.agents/skills/animare/scripts'
& $py -B "$tool/flow.py" doctor
```

For [layer separation and motion checks](layers.md), you can stop installing tools here. Run `& $py -B -m tools.split_example private/split` and open `private/split/review/index.html`. This CPU workflow takes a motion plan and cropped PNGs. Beacon below uses a separate rig layout.

```powershell
$case = 'private/beacon'
& $py -B beacon.py $case
& $py -B -m turnrig check "$case/source/layout.json" "$case/source/poses.json"
& $py -B -m turnrig verify "$case/v01/input"
```

Look for 8 files in the manifest, 4 layers, 2 parameters, 2 controls, 6 keyforms and 1 mask. The drawing is in `source/`, the test poses in `stills.json`, and the frozen data in `v01/input/`. Copy just the latter folder and run `python -B -m turnrig verify <copy>` to check portability. Saving the manifest digest separately pins what was checked. A self-consistent manifest by itself cannot authenticate its author.

This is a useful stopping point without the editor. An input has no runtime or selectable build yet. The doctor command reports the tools it finds. A path or file hash does not establish compatibility.

## 2. Export and reopen

Install [PSD2Live](https://github.com/tsunehimatoi/psd2live/releases/tag/v3.6.7) separately. The adapter targets **3.6.7** and its headless MCP tools. Substitute the real executable path. Each job creates a dedicated local editor session with temporary storage. It does not attach to an open desktop project.

```powershell
$env:PSD2LIVE_EXE = (Resolve-Path 'path/to/PSD2Live.exe').Path
& $py -B "$tool/flow.py" build $case v01
& $py -B "$tool/flow.py" check $case --version v01
& $py -B "$tool/flow.py" select $case v01 --note 'Beacon'
& $py -B "$tool/flow.py" check $case --reopen
```

Check `v01/build/` for a `.psd2live` project, `.cmo3`, the runtime folder, both export reports, `authoring.json` and `receipt.json`. Read any losses. A completed build is verified by reopening the saved project and comparing the VTube Studio export. The .cmo3 file is hashed, but opening that file in Cubism Editor is a separate check.

A lower-level entry is `python -B -m turnrig rebuild INPUT NEW_OUTPUT --editor EXE --cmo3`. An existing build directory is never a target for a fresh compile. Use `python -B -m turnrig verify INPUT --built OUTPUT` for a read-only comparison. Add `--editor EXE` to re-export the saved project in temporary storage.

## 3. Verify actual movement

The optional offscreen path uses a compatible [PSD2Live renderer](https://github.com/tsunehimatoi/psd2live/tree/v3.6.7/native/live2d_renderer) with its shaders and the separately obtained components described by that project. The editor executable alone may not provide this library. Use a trusted library built for the host. For video, put FFmpeg with H.264 encoding on the PATH.

```powershell
$env:ANIMARE_RENDERER = (Resolve-Path 'path/to/live2d_renderer.dll').Path
& $py -B "$tool/flow.py" render $case "$case/stills" --poses "$case/stills.json" --size 512
& $py -B "$tool/replay.py" $case "$case/clip" Test --size 512
& $py -B -m turnrig.review compare "$case/stills/center.png" "$case/stills/right.png"
```

The amber pointer moves 224 px between left and right. Comparing `right` to `both` should move it up 36 px at the same horizontal coordinate. Check `stills/frames.json` for a matching neutral return. The four-second clip uses motion group `Test` from `source/groups.json`. The player advances one frame before each read. `clip/playback.json` should show 120 decoded frames and a `ParamSlide` range close to −1 through +1. This tests one synthetic model on one backend. Opening the result for live tracking requires a separate check of mappings and sensitivity.

## 4. Work from a portrait

Open the checkout in a coding agent that supports project skills. The [skill](../.agents/skills/animare/SKILL.md) and its scripts resolve `turnrig` from the repository. Keep them together. The [production guide](../.agents/skills/animare/references/production.md) describes the input schema and the work the agent must do for each drawing. The [revision guide](../.agents/skills/animare/references/revision.md) covers comparison and recovery.

- `intake` preserves the exact supplied file. It does not separate the character. Keep the case in `private/` or outside this checkout. Save the per-drawing recipe and changes alongside the local version.
- `freeze` checks named layer files, sizes, paths and pose keys. It optionally includes named motions, atlas placement and a matching client profile. Images and profiles stay local. A motion with an attached sound file is currently unsupported.
- `select`, `undo` and `redo` update a checked local pointer. They do not change a player installation. Keep every accepted folder. Restore missing bytes from the original backup. If a build stops partway, copy its verified input to a new version and retry there.
- [Inspect the runtime](../inspection/README.md) for missing references, duplicate writers and exact output IDs. Compare direct input mappings with authored motion and any physics outputs.

<a id="geometry"></a>
## Geometry and image checks

| Symptom | First check |
| --- | --- |
| The head appears to lunge | Use [fixed garment anchors](../turnrig/review.py) to remove framing drift, then compare nose, chin and collar travel. [Turn Lab](engineering-notes.en.md) separates silhouette changes from fixed material points. |
| The ear stretches or floats | [Fit attachment](../turnrig/articulation.py) with visible landmarks, then check [neck motion](../turnrig/cervical.py), [actual occluders](../turnrig/occlusion.py) and [rear hair roots](../turnrig/scalp.py). [Tests](../tests/test_scalp.py) demonstrate a skipped attachment when the parent paths disagree. |
| A line appears softer | Compare matched frames with `python -B -m turnrig.review compare A.png B.png --box 20 20 120 120`. Lost alpha, edge energy and signed alignment measure different problems. A displaced line can keep its energy. |
| An endpoint passes but the middle fails | [Key checks](../turnrig/model.py) cover both diagonals at supplied forms. [Joint probes](../turnrig/jointcheck.py) sample interpolated cages. [Head checks](../turnrig/headcheck.py) require a verified build and named, separate layers. Run `python -B -m turnrig.headcheck --help`. |

To fit a positive uniform scale and translation, supply `python -B -m turnrig.review align pins.json` with pairs like `{"strap":[[10,10],[20,20]],"badge":[[40,30],[80,60]],"hidden":null}`. Each pair is view then front. Use several landmarks on stationary parts. Inspect residuals before using the transform. The command reports measurements and leaves the images untouched.

Ear landmarks use screen sides. Anatomical layer names reverse those sides in an unmirrored portrait. No threshold guarantees a natural-looking result. The adapter currently rejects a warp nested under a rotation. Check the entire transition in a real player.

## Tests

```powershell
& $py -B -m unittest discover -s tests -v
& $py -B -m unittest discover -s inspection -v
& $py -B -m unittest discover -s dialogue -v
node --test controls/test.mjs
```

For integration checks, set `$env:ANIMARE_TEST_EDITOR = $env:PSD2LIVE_EXE` before running the tests. The Beacon native test additionally looks for `ANIMARE_RENDERER`. Optional edge extension uses Node.js and pngjs 7.0.0. With pngjs resolvable from the checkout, set `$env:ANIMARE_TEST_BLEED = '1'`. Check skipped tests in your own run. The JS controls use only built-ins.

<a id="scope"></a>
## What is included

ANIMARE supplies the authoring workflow, validation and local client code, review tools, synthetic fixtures and control experiments. The editor generates the project and compiles the runtime. The optional native library evaluates the model. FFmpeg encodes video. None of these external implementations ships here. Check their terms separately.

[The offline viewer](studio.html) plays a finished video. Its display controls use the uniform color transform from the [lighting experiment](studio/actor.frag). For a separate WebGL 2 integration the fragment shader expects a premultiplied character layer, viewport origin, normalized crop, linear fill color and exposure, temperature, side and rim controls. A flattened clip has no separate character alpha. The public workbench uses its own synthetic project. Character textures and original motion data stay private.
