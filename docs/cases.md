# What ANIMARE has demonstrated

[Home](../README.md) · [简体中文](cases.zh-CN.md) · [Build and verify](build.md) · [Layer experiments and recent findings](research.md)

For the shape of a turn, start with [Afterglow](#turns). For long hair and upper-body motion, see [Pip](#attachments) and [Studio](#studio). If you have a single front view, jump to [GPT娘](#gpt).

Each study covers a different stage of the project. **Creator acceptance** means the creator tried a version and chose to keep it. **Model measurements** use actual rigs with controlled inputs, which may be scripted. **Public examples** are available to run locally. Character projects remain private, so the examples cannot reproduce all the images discussed here.

<a id="development-notes"></a>
<a id="turns"></a>
## Afterglow · Keeping the same face through a turn

The eyes, nose and mouth all moved, yet the face looked flat halfway through the turn. R09 added more local deformation. The creator still preferred R07. We fixed the camera and looked at when the far eye narrowed, the cheek opened up, the jaw turned and the ear became visible.

**One side first.** R10A used a left-turn drawing to revise keyforms for the eye sockets, far cheek, jaw, nose, lips, ear and hair. R10B added painted details at the nose tip, inner ear, cheek and hair clip. The creator saw a clear improvement in A and little additional benefit from those four details. The next iteration concentrated on the other side and both intermediate poses.

**R11 used five drawings across the turn.** The front view established the face. Each direction had its own endpoint and halfway drawing. The upper lid, eye white and brow followed a common socket while the iris could move independently. The halfway corrections faded to zero at the front and endpoints. Drawing each side separately also kept the braid, colored strands and clip on their intended sides.

| RMS distance from four eye corners to the reference, fixed camera | R10A | R11 |
| --- | ---: | ---: |
| Halfway left | 6.37 px | 1.00 px |
| Halfway right | 11.44 px | 1.05 px |

Measurements used an 896 × 896 frame. The labels 15 and 30 identify drawing targets. Physical yaw was never calibrated. The corners were used in the fit, and the right endpoint was also revised. These measurements describe agreement with the intended composition. The judgment of naturalness came from watching continuous motion.

**The creator accepted R11 for personal use after trying it in VTube Studio.** The client reported 50 ArtMeshes and 41 parameters, including 14 physics parameters. Native playback checks covered six expressions, blinking, gaze and physics outputs. Some gaps in the hair remained.

[Turn geometry](engineering-notes.en.md) · [Interactive synthetic example](index.html) · [Alignment and checks](build.md#geometry)

<a id="attachments"></a>
## Pip · Keeping ears, neck and long hair connected

Pip’s layers were separated from a front drawing. Additional views guided the intermediate poses and endpoints. Version 02 exported and returned to neutral, yet the head lunged forward, the ears stretched, the neck stayed stiff and a cut edge appeared behind a shoulder. Version 03 coordinated head positions across yaw and pitch while separating the neck base, rib cage, shoulders and weight shift. The creator still saw problems with the ears and neck in use.

**Version 04 preserved the turn range while revising the ear roots, occlusion and neck contour separately.** With the shoulders fixed, the nose traveled 320.88 px horizontally in both builds. The following comparisons used matched inputs.

| Observation | Pip 03 | Pip 04 |
| --- | ---: | ---: |
| Horizontal ear-root drift relative to temple hair, screen left / right | 51.33 / 50.59 px | 11.23 / 11.52 px |
| Poses exposing the top of the neck by more than 1% of neck width | 100 / 2,268 | 0 / 2,268 |

The first row tracks fixed points on the compiled models at the −7.5 and +7.5 turn settings. The second covers only the sampled poses. Two strict comparisons still flagged changes in neck curvature relative to neutral and a few neck pixels in the front view. The creator accepted 04 at this stage and judged the overall quality comparable to Afterglow. Later variants are evaluated separately.

The accepted rig had **50 layers, 26 parameters and 911 keyforms**. Two local builds from identical inputs produced 15 matching runtime files, byte for byte. This checks the repeatability of the build after the art and rig were prepared.

### Root drift, follow-through and contact

- **Which part should the roots follow?** On a simplified head, we removed an ear-edge clip that had no corresponding foreground strand. The face and front hair provided the occlusion. We coupled the rear roots to the ear attachment while retaining tip motion. At level pitch, peak relative displacement between the near ear and the roots fell from roughly 84 px to 10 px on each side. A separate Pip test build also improved. The delivered model stayed intact.
- **How long does hair keep moving?** An earlier 60 Hz stop test on Afterglow R03 measured 26 frames for the front hair and 24 for the back to settle within 5% of peak response. The two longer tips took 52 and 58 frames. The shorter hair could settle while the tips were still swinging.
- **Can hair intersect an ear?** A Pip experiment moved temple hair only where a contact estimate triggered a correction. Of 1,680 frames across four motions, 91 triggered it. Estimated penetration decreased in all 91. The other 1,589 retained identical vertices and opacity. Visible clipping at the ear or a seam within a lock can still occur. The geometry check cannot settle that visual question.

Public components include [head and neck checks](../turnrig/headcheck.py), [root attachment](../turnrig/scalp.py), [occlusion](../turnrig/occlusion.py) and [synthetic contact experiments](../controls/README.md).

<a id="revision"></a>
## One revision · Hide the cut behind the shoulder

A known problem on the simplified head made a useful editing test. During an abrupt stop, the cut end of a lock emerged from behind the stationary shoulder on screen right. We extended only the hidden end and kept its driver. Both versions ran with the same camera and motion.

- All 11 control values matched on each of 418 frames. The number of frames where the end lost all overlap with the shoulder fell from **9 to 0**.
- We selected the repair, undid it and restored it. Checks covered 17 poses after each reopen. Undo matched the original pixel for pixel. Redo matched the repair pixel for pixel.

The shoulder was fixed. A moving shoulder or strands changing draw order need separate tests. [Revision procedure](../.agents/skills/animare/references/revision.md) · [Image comparison](../turnrig/review.py)

<a id="performance"></a>
## Can gaze, mouth and body move independently?

Local variants of Pip 04 used scripted signals on real rigs to hold other conditions constant.

- **Gaze during a wink.** Each eye was calibrated separately. Injecting a bad direction into the closing eye made shared gaze jump even further when we simply amplified the input. A wink guard kept horizontal gaze stable in that trial. Tracking loss and recovery were also tested.
- **Different mouth shapes at the same opening.** At a smile setting of 0.65 and opening of 0.50, the visible mouth cavity measured **33, 74 and 88 px** across for rounded, neutral and spread shapes. A separate control pressed the lips when closed. Simulated speech cues drove these controls. Live speech recognition and audiovisual sync remain unverified.
- **Leaning with the head held still.** In the extended Studio rig, peak displacement was **0 px** at the nose and **26.45 px** at the chest ornament. The shoulders could lift alternately. Manual controls covered torso turn, lean, weight shift, breath and each shoulder. These tests used presets and manual control. Body tracking remains unverified.

[Synthetic control examples](../controls/README.md) · [Inspect competing parameter writers](../inspection/README.md)

<a id="studio"></a>
## ANIMARE Studio · Compare two versions at the same instant

| Environment | What it does |
| --- | --- |
| [Offline Studio](../studio/README.md) | Open the Signal project, alternate two turns at the same pose, isolate a point and direct a branching show. Manual preview holds physics fixed. |
| Local character experiment | Pan and zoom, scrub two synchronized views, inspect the eyes, mouth and hair tips, and restore a saved pose, camera and time. Presets play back precomputed native mesh and physics results. Manual poses use interpolation. |
| Local lighting experiment | Change the background, character exposure, ambient color, warmth, side light, rim light and full-frame grade independently. Save and import settings. Changing only the background left the character pixels intact in browser checks. |
| [Public clip viewer](studio.html) | Seek, change speed, zoom and compare four full-frame looks on the 120-frame GPT娘 clip. The background is baked in. A separate [shader](studio/actor.frag) requires an isolated character layer for character lighting. |

The workbench is available without the private projects. The separate clip viewer loads only the approved footage. A separate fine-line study compared higher sampling on stills while retaining the original motion output. Check for missing layers, edge transparency and positional drift before changing the sampling method.

<a id="dialogue"></a>
## Interactive portraits · Three performances of one scene

An Afterglow browser scene ran about 30 seconds per path. A character could glance over before speaking or wait a beat before replying. Three versions shared the same lines and choice. One cut between stills, one combined regular motions and expressions, and one used cues written for each line. The creator found the second performance more lifelike.

Checks covered both branches, pausing, interruption, mid-line save and restore, and returning to make a different choice. Three versions, two paths and sound effects on or off produced 12 complete runs. The scene remains local. The public [dialogue clock](../dialogue/README.md) uses synthetic signals to test seeking and channel handoff. Voice acting, reuse with other characters and game-engine integration remain open.

<a id="ice"></a>
## Ice · Why acceptance has separate steps

An early rig could blink, open its mouth and switch expressions. A later glance passed engineering checks and the creator still rejected the motion. Fast turns during live tracking also produced unintended blinks. Since then the project has recorded reopening a project, seeing the intended motion, getting the right live input and the creator’s visual judgment as separate outcomes.

<a id="gpt"></a>
## GPT娘 · How far can one front view go?

A coding agent separated, filled and rigged an unfamiliar drawing with no additional views. Version 6 played offline, but VTube Studio initially mapped only 8 of 16 channels. After corrections to the mappings, crop and mesh, the creator accepted the small turn, blink and mouth movement in version 9.

[Right-turn still](media/GPT.jpg) · [Watch the right turn](https://raw.githubusercontent.com/hxqqxh1234-alt/ANIMARE/main/docs/media/GPT.mp4) · After extracting the ZIP, open the [offline viewer](studio.html).

The creator chose the stronger right turn for this excerpt. It preserves 120 consecutive frames at 30 fps from a 14-second offscreen model playback. It shows only one direction. No in-between frames were generated for the edit and no webcam feed was used. The original illustration came from a sticker. Only approved previews and an excerpt of the adapted model are shown. GPT娘 is the name of this unofficial character study.

**Scope of this trial.** The ±18 yaw range is a control setting. An approximately 30° turn and a paired test with and without additional views remain open for this drawing. The hair and ribbon motion is keyed. This model has no physics groups. The hair physics studies above used other rigs.

**Same-machine rebuild.** The public tools started from authored layers and keyforms. All 6,720 parameter readbacks matched across 420 frames. Ten of 11 runtime files matched the accepted version byte for byte. The compiled model and some rendered pixels differed.

<details>
<summary>Who did what and what broke</summary>

### Who did what?

- The creator supplied the art, set the target, reported tracking and crop problems in the player, and decided what to accept.
- A coding agent interpreted the layer order, prepared individual pieces and hidden overlap, wrote drawing-specific controls and revised the result.
- ANIMARE recorded the input, checked geometry and references, directed the editor and compared exports and poses under matched conditions.
- External tools compiled the project, evaluated the model and supplied live tracking. The final rig had 26 layers, 16 parameters, 28 warp controls, 126 keyforms, two masks and four expressions.

### Why a saved project still needed repairs

| Symptom | Finding | Check retained |
| --- | --- | --- |
| Unexpected expression set | Exported expressions differed from the authored list. | Decide generation settings before authoring. Read back exported expression and physics references. |
| Stills worked but playback failed | Rewriting 18 exponent-form numbers as equal decimals restored playback in one controlled trial. A separate fixture failed with compact JSON. | Write indented motion files with plain decimals and actually play them. This is a local backend observation. |
| The head did not return to neutral | An extra idle driver was active. | Separate the authored axes and check each live mapping again. |
| Version 6 rebuilt offline but failed in use | The default client mapped only 8 of 16 channels. A cropped border also exposed missing coverage. | Version 7 restored tracking mappings. Versions 8 and 9 revised the borders and mesh. The creator accepted version 9 in the player. |

</details>

<details>
<summary>Project reopening, file checks and pixel comparisons</summary>

### Can the public tools rebuild this result?

The public toolchain rebuilt the existing version 9 layer and pose bundle on the same machine. The original accepted build stayed untouched. Both were replayed with the same renderer.

| Comparison | Observation |
| --- | --- |
| Save and re-export the new project | All 11 runtime files matched the new build |
| New versus previously accepted runtime | 10 of 11 matched byte for byte. The compiled `.moc3` differed. |
| 420 frames and 16 parameter values per frame | All 6,720 readbacks matched |
| Two full RGBA comparisons | 345 and 344 frames matched exactly. Differences totaled 1,852 and 1,854 pixel locations across the respective runs. |
| Native frames corresponding to the public excerpt | Both runs had 96 of 120 exact frames and 726 differing pixel locations in total |
| Previously accepted build against itself | 420 of 420 frames matched exactly |

Measurements were made before video encoding at 1448 × 1448. A difference in any RGBA channel counts once per pixel per frame. The two full comparisons disagreed at two pixels on one frame. A small count alone cannot tell whether a change falls on an important line. All published media comes from the accepted build.

The most useful discrepancy emerged in a large grid. One editor change accepts up to 16 independent translations. The first change can alter the bounding box used by the next. Reusing the initial width and height displaced one head grid by about 1.34 px. The [adapter](../turnrig/compiler.py) now tracks the evolving bounds. A [regression test](../tests/test_authoring.py) checks operation 17.

This starts at an **already authored bundle**. It does not answer whether another operator could achieve the same result with unfamiliar art. Character inputs, motion data and model files remain private. [Beacon](build.md) exercises the toolchain with an independent fixture.

</details>

<details>
<summary>Session time and subscription usage</summary>

### How long did one run take?

The local record on 22 December 2026 lists **GPT-6.3 Astra, xhigh, Fast mode (2×)**.

| Production session | Elapsed |
| --- | ---: |
| First delivery through v06 | 23 min 24 s |
| Revisions v07–v09, installation and checks | 20 min 26 s |
| Routine production total | **43 min 50 s** |
| Two additional VTS import diagnostics | 3 min 25 s |
| Including those diagnostics | 47 min 15 s |

The routine production turns recorded about 29.20 million cumulative tokens, including 28.81 million cached input tokens. This includes repeated context. Timing excludes preparing the artwork, environment setup, user activity, feedback gaps, coordination and independent checks. Incremental spending under a subscription depends on remaining allowance. A per-case allocation would require actual subscription spend, an allocation rule and a count of accepted results. This single trial is neither a quote nor a throughput guarantee.

</details>

## What you can verify from the repository

[Signal](progress.md) adds a second instrument with eight layers. Follow the [motion guide](motion.md) to compare native and authored turns, replay the cord and inspect matched stills.

Run the four-layer [Beacon](build.md) instrument through save, reopen, export and native playback. The local integration test measured a 224 px horizontal sweep and a 36 px lift, then checked 120 decoded frames. Outputs include an editable project, a `.cmo3` file and a VTube Studio package. The reopen test uses the saved `.psd2live` project. The `.cmo3` file was hashed. Opening it in Cubism Editor remains unverified.

## A stronger next test

Have a new operator bring unfamiliar artwork into a clean environment. Agree on the intended turn, eye, mouth and hair behavior first. Preserve the first build, failed attempts, manual intervention, extra views and final outcome. Count runnable and personally accepted results separately. Many revisions of one character still count as one case.
