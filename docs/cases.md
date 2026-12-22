# How far can one front view go?

[Home](../README.md) · [简体中文](cases.zh-CN.md) · [Build and verify](build.md)

<a id="gpt"></a>
## GPT

**This trial started with one front-facing illustration.** The subject was new to the workflow. The goal was to preserve her expression through a small head turn, blink, speak and respond to live input in VTube Studio. The creator accepted the ninth iteration after several production and playback failures.

[![A finished model frame of GPT looking right](media/GPT.jpg)](media/GPT.mp4)

[Watch the right turn](https://raw.githubusercontent.com/hxqqxh1234-alt/ANIMARE/main/docs/media/GPT.mp4) · After extracting the ZIP, open the [offline viewer](studio.html).

The creator chose the stronger right turn for this excerpt. It preserves 120 consecutive frames at 30 fps from a 14-second offscreen model playback. It shows only one direction. No in-between frames were generated for the edit and no webcam feed was used. The original illustration came from a sticker. Only approved previews and an excerpt of the adapted model are shown. GPT is the name of this unofficial character study.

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

**Limits.** A yaw control range of ±18 is not a calibrated camera angle. A large turn around 30° and a paired experiment with and without extra views are still open. Hair and ribbon movement in this clip is keyed. The runtime has zero physics groups. A live hair experiment would need to show stops, overshoot and settling.

### Can the public tools rebuild this result?

The public candidate rebuilt the existing version 9 layer and pose bundle on the same machine. The original accepted build stayed untouched. Both were replayed with the same renderer.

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

<a id="development-notes"></a>
## Development notes

### Ice · Make failures repeatable

Early builds blinked, opened their mouths and ran locally. Enlarging the output exposed double lines and cracks. A later glance passed engineering checks but the creator rejected its motion. Rapid turns also triggered unintended blinks in live use. Build completion, playback, live testing and visual acceptance became separate entries.

### Afterglow · Give the middle of a turn depth

The creator found R09 less natural than R07 despite further local deformation. A matched comparison first used a new view to constrain the cheek, eye sockets and chin. Another version added nose, inner ear, shading and hairpin work on top. The structural change helped, while the extra detail showed little additional value in that trial. Intermediate views and the opposite side followed. R11 was accepted for personal use with some hair coverage still unresolved. This motivated [Portrait Turn Lab](engineering-notes.en.md).

### Pip · Turn a production failure into a regression

Version 2 produced a complete runtime but the head lunged, the ears and neck slipped, hair moved as a sheet, a gap opened behind a shoulder and the torso stretched. Inspecting attachments with foreground occluders removed separated missing paint from incorrect motion. Restoring the occluders in stages exposed the difference. Version 4 met the creator's personal standard. Fast crossings, hair cuts and real-time physics still need scene-specific checks.

### Related experiments

- [Motion and contact](../controls/README.md) uses synthetic inputs for inertia, contact, blink protection and speech channels. Body motion uses authored or manual inputs. Body tracking and audio recognition have not been implemented.
- [Runtime inspection](../inspection/README.md) distinguishes missing parameters, missing mappings and competing writers. Compare the same model, camera and motion before deciding to modify a player.
- [Branching dialogue](../dialogue/README.md) arose from a performance trial. The creator preferred the take with small reactions and pauses. The public fixture checks timing, choice and restoration. It contains no original scene, voice track or complete game.

## A stronger next test

Have a new operator bring unfamiliar artwork into a clean environment. Agree on the intended turn, eye, mouth and hair behavior first. Preserve the first build, failed attempts, manual intervention, extra views and final outcome. Count runnable and personally accepted results separately. Many revisions of one character still count as one case.
