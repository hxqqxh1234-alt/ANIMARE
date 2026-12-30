# Check layers before rigging

[Home](../README.md) · [简体中文](layers.zh-CN.md) · [Research and counterexamples](research.md) · [Build a rig](build.md)

**Start with a movement.** If the buckle slides, the shadow follows it and the stripe stays on the cloth. If the buckle comes off, the stripe should continue underneath. Write down which of these states you need before drawing a mask.

[![A and B at rest, followed by matched close-ups after the buckle shifts.](split.svg)](research.md)

[Download the ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip), extract it and open `docs/split.html` locally. **At rest → Move → Zoom in → Remove** shows how the gap opens. **Compare the stud** shows a change you might reasonably leave alone. The page includes its images and measurements. GitHub's file view displays the HTML source.

## Run the examples

From the repository root, use Python in a fresh environment. The [build guide](build.md) shows the Windows setup. The checks below need Pillow, NumPy and OpenCV. They run on the CPU without an editor, model weights, network service or GPU. Choose fresh output directories for each run.

```powershell
python -m pip install -r requirements.txt
python -B -m tools.split_example private/split --standalone
python -B -m tools.exposure_example private/exposure
python -B -m tools.cutout_example private/patches
python -B -m tools.strand_example private/ribbons
```

| Generated files | Look for |
| --- | --- |
| [Buckle](../tools/split_example.py) · `private/split/preview.html` | 0 visible differences at rest, 60 after a forward shift and 156 after removal. `review/report.json` contains all results. The optional flag also draws `comparison.svg`. |
| [Two covers](../tools/exposure_example.py) · `private/exposure/result/report.json` | Moving everything together reveals 0 missing pixels. Separating the covers reveals 938. Removing both reveals 2,345. Removal tests the backing beyond the intended motion. |
| [Local patches](../tools/cutout_example.py) · `private/patches/{buckle,dash,bar}/result/` | Compare `receiver.png` and `foreground.png` with the separately saved `reference/` files. Look at the opening, the repeating dash and a line whose two visible ends cannot establish continuity. |
| [Ribbons](../tools/strand_example.py) · `private/ribbons/roots/review.png` | The red overlay marks a strip that may be following the wrong piece. Check the [attachment and depth tests](#strands) separately. |

<a id="plan"></a>
## Use your own cutouts

Supply a registered source image, cropped PNG layers and a plan. The tools measure your choices. A person or an agent working with the drawing still has to decide where to cut and which hidden surfaces to paint. Keep your originals and output under `private/` or outside the checkout. Reports include images and layer names.

**1. Describe what moves.** The generated `private/split/plan.json` uses canvas pixels with positive x rightward and positive y downward.

```json
{
  "format": "animare.split/1",
  "canvas": [640, 400],
  "view": [320, 200],
  "actions": {
    "Buckle": {"shift": [14, 8], "over": ["Cloth"], "followers": ["Shadow"]},
    "Stud": {"shift": [-8, 4], "over": ["Cloth"]}
  },
  "together": {"Together": ["Buckle", "Stud"]}
}
```

- Each action runs independently. The checker tests both signs of a nonzero integer shift and then removes the group. Use `null` for removal only. Followers always move with their parent. Give a separately switchable piece its own action. `together` adds combinations.
- `over` names the surfaces expected to appear. Use `[]` for a known free edge. Omit the field if the backing is unknown. The [preflight check](../turnrig/split_plan.py) will flag it.
- `view` gives the full image's intended display size, preserving aspect ratio without upscaling. Omit it when uncertain. Use `"critical": true` on features where even a small change needs inspection.

**2. Export the actual layers.** Follow `private/split/v01/layout.json`. The top-level fields are `width`, `height`, `source` (SHA-256 of the original file), `origin` (`top-left`), `order` (`bottom-to-top`) and `layers`. List every visible layer in draw order, including stationary layers. Each row has a unique `id`, a relative `path` to a single straight-alpha RGBA PNG, its file SHA-256 in `hash` and integer `x, y, w, h` within the canvas. The [example exporter](../tools/split_example.py) writes these values from the real crops.

The command accepts ordinary alpha-over layers. Preserve the same source and camera for both versions. A `psd2live-layout` rig, implicit clipping, hidden groups, blend effects and deformed meshes require separate evaluation. Export the effective static layers or check the actual model in its editor.

**3. Map meaning to layer IDs.** Use `private/split/map.json` as a starting point. Each role maps to one or more real IDs. Roles named like their only layer need no mapping. Two independent roles cannot claim the same layer. Coordinates are half-open rectangles `[left, top, right, bottom]`. A mask can instead be `{"origin":[x,y],"path":"mask.png"}`, using a relative 0/255 grayscale PNG. Add `sha256` to pin its bytes.

```json
{
  "roles": {"Buckle":["buckle"], "Shadow":["shade"], "Stud":["stud"], "Cloth":["cloth"]},
  "checks": {
    "frame": {"action":"Buckle", "receiver":"Cloth", "carry":[230,192,238,204],
              "open":[270,177,340,221], "support":[230,192,238,204]}
  }
}
```

| Field | What is checked |
| --- | --- |
| `carry` | The primary piece itself owns the visible mark at rest. A follower cannot stand in for it. |
| `open` | The primary piece has an opening there. The material behind it may still be solid. |
| `support` | The group covers this spot at rest. Removing it must reveal the named layer with alpha ≥ 250. |
| `air` | The named backing must have zero alpha there, even if a deeper layer is opaque. |
| `scope` | Keep this area for review alongside the pixels the motion actually uncovers. It grants no painting rights. |

Only mark locations you can justify. The primary coverage and upper-layer tests use alpha 128 as a screening boundary. Inspect mixed edges separately.

<a id="report"></a>
## Compare two versions

These commands reuse the generated fixture. Substitute your files for a real job. Each version can have its own map. Compare the two versions under the same plan.

```powershell
python -B -m turnrig.split_review plan private/split/plan.json
python -B -m turnrig.split_review check private/split/plan.json private/split/source.png private/split/v01/layout.json private/first --map private/split/map.json
python -B -m turnrig.split_review check private/split/plan.json private/split/source.png private/split/v02/layout.json private/pair --map private/split/map.json --before private/split/v01/layout.json --before-map private/split/map.json
```

**Expected exit codes are 0, 0 and 1.** The last command deliberately reports the damaged stripe. Open `private/pair/index.html` beside `report.json`. Keep the folder together.

1. **Start at rest.** `neutral` compares each full composite with the original, including alpha and ignoring RGB only when both pixels are fully transparent. White pixels in `difference.png` locate current differences. `returnExact` separately checks whether replay returns to its starting image.
2. **Move, reverse and remove.** Inspect the released area and the largest change anywhere. The first isolates what the piece uncovers. The second includes what it newly covers. The comparison subtracts each version's own resting appearance. Check [layer identities](../turnrig/split_surfaces.py) even when two materials share a colour.
3. **Decide at the right scale.** [Display measurements](../turnrig/motion_review.py) average signed changes on the declared display grid over light and dark backgrounds. Inspect at full size and at the intended size. The [routing thresholds](../turnrig/split_review.py) prioritize review. They have no perceptual calibration.

`checked` exits 0 when no automatic alert remains. It can still request a first look or leave a tiny detail for a human. `review` and `blocked` both exit 1. Inspect `alerts` for changes and `blockers` for violated claims. Invalid input to `split_review` exits 2. A successful check does not certify the hidden drawing or a future rig.

## Repair only the exposed material

Start with the [two-cover example](../turnrig/exposure.py). Compare relative movement in the backing's coordinates and inspect intermediate poses. Mark a real opening separately from a missing backing. A fully transparent composite rules out an opaque visible layer there. An opaque composite cannot tell you whether the front layer has a hole.

For a colour check, see the `paint` section in the generated map. Each job targets a single `receiver`. `allowed` names possible colour donors, `forbidden` excludes contaminated areas, `repair` names the fully hidden patch and `surface` can constrain the connected material. Optional `samples` declares the locations actually used. [Sampling rules](../turnrig/sampling.py) require opaque matching source and backing colours, no overlying alpha, and a four-connected route to the patch. Earlier coverage can veto newly exposed donors. Preserve manual work for disconnected regions. The checker can validate a declaration but cannot observe an external brush.

For a single opaque RGB crop, inspect [the extraction job](../turnrig/cutout.py) generated under `private/patches`. These optional commands keep alternatives separate.

```powershell
python -B -m tools.review_openings private/patches/buckle/job.json private/opening --point 166 87 --lift
python -B -m tools.review_bands private/patches/bar/source.png private/patches/bar/result/repair.png private/patches/bar/result/receiver.png private/bands --samples private/patches/bar/result/observed.png --coverage private/patches/bar/front.png --stop 0.25 0.75
python -B -m tools.review_motion private/patches/bar/job.json private/alternatives --a private/bands/1/join.png private/patches/bar/result/foreground.png --b private/bands/1/break.png private/patches/bar/result/foreground.png
```

The chosen point tests an opening. The line alternatives share a foreground. Compare the joined and interrupted versions after movement and removal, then check both at rest. Fully hidden strokes can admit more than one answer. [Alpha bounds](../turnrig/alpha_bounds.py), [line continuation](../turnrig/continuation.py) and [stage-by-stage edge checks](../turnrig/fidelity.py) provide separate diagnostics.

<a id="strands"></a>
## Which strand should carry a stroke?

The ribbon fixture deliberately assigns a 12-pixel green strip to the orange layer. It makes three independent tests easy to inspect. Run these after `tools.strand_example` to repeat them with fresh outputs.

```powershell
python -B -m turnrig.strand_motion private/ribbons/source.png private/ribbons/plan.json private/ribbons/layout.json private/ribbons/anchors.json private/roots
python -B -m turnrig.strand_pins private/ribbons/source.png private/ribbons/plan.json private/ribbons/layout.json private/ribbons/pins.json private/contact.json
python -B -m turnrig.strand_depth private/ribbons/source.png private/ribbons/plan.json private/ribbons/layout.json private/ribbons/slots.json private/depth.json
```

- [Motion ownership](../turnrig/strand_motion.py) compares paths to two interior anchors. The overlay flags 1,008 pixels in this crop. At a crossing, a path can jump to a similarly coloured strand. Trace both ends and preserve real gaps before changing a mask.
- [Contact](../turnrig/strand_pins.py) checks the specified piece against its mount. Four of six separating states lose contact under rigid translation. The centreline alternative lets the root follow the clasp and the tip move freely. A centreline cannot verify root width, mesh deformation or physics.
- [Draw order](../turnrig/strand_depth.py) moves `Outer` just below `Inner` without changing its motion. At rest there is no visible change. Three of twelve states differ. A shared motion does not require a shared drawing depth.

For your own layers, the three commands accept `--mapping` for role aliases. Keep competing interpretations when no planned action separates them. Check actual deformation, settling and return in [native playback](build.md) before accepting a rig.
