# ANIMARE

[简体中文](README.zh-CN.md) · [Download ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) · [Build guide](docs/build.md) · [Characters and experiments](docs/cases.md) · [Commit feed (Atom)](https://github.com/hxqqxh1234-alt/ANIMARE/commits/main.atom)

**Create and revise an editable Live2D® portrait through conversation, starting with one illustration.** ANIMARE aims to help people with no rigging experience make a character they want to use in VTube Studio.

## December 30, 2026 · What moves with a layer?

Two layer stacks reproduce the same drawing pixel for pixel. Move the buckle 14 pixels right and 8 down. **A 10 × 6 px gap opens in the gold stripe** just to the left of the buckle in B.

[![A and B match at rest. With the buckle shifted, the stripe in B stops short of the frame.](docs/split.svg)](docs/layers.md)

**Try it offline.** [Download the ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip), unzip it and open `docs/split.html`. Select **At rest → Move → Zoom in → Remove**. The example uses simple shapes and needs only a browser.

[Check your own PNG layers](docs/layers.md) · [Rebuild the example](tools/split_example.py) · [Research results and failures](docs/research.md)

## How a revision works

> Halfway through the turn, her far eye looks too wide. Adjust that part of the movement. Keep the front and side poses, and let me scrub both versions with the same camera.

You describe the performance and judge the result. A coding agent separates the artwork, fills in hidden areas and writes the rig for that drawing. ANIMARE keeps the inputs for each revision, checks meshes and occlusion, and drives an external editor to produce a `.psd2live` project, a `.cmo3` file and a VTube Studio package. You can compare matching poses and return to an earlier build.

**A front view is enough to start.** For wider turns, additional drawings show how much the far eye narrows, how the cheek opens up and when the hair covers the ear. The project has tried both approaches on different characters.

## From rigging to interactive performance

These results come from separate characters and local prototypes. Read the [case notes](docs/cases.md) for the evidence, or start with the [project skill](.agents/skills/animare/SKILL.md) and [public examples](docs/build.md).

| Goal | Observed result |
| --- | --- |
| [Turn both ways and keep the expression](docs/cases.md#turns) | Five drawings guided the eye sockets, jaw and ears through both turns. The rig retained independent gaze, blinking, six expressions and hair physics. |
| [Keep ears, neck and long hair attached](docs/cases.md#attachments) | The ears drifted less at the same turn range. Across 2,268 poses, cases of upper-neck exposure beyond 1% of neck width fell from 100 to 0. Abrupt stops revealed how individual locks settled. |
| [Direct the face and upper body](docs/cases.md#performance) | With a fixed opening and smile, the mouth could round or spread. A local rig could lean, shift weight and lift alternate shoulders. During one lean the chest ornament moved 26 px while the nose stayed still. |
| [Review a performance in ANIMARE Studio](docs/cases.md#studio) | The local workbench supports free framing, synchronized views, frame stepping and saved camera positions. A lighting prototype separates the background, character lighting and final grade. |
| [Stage interactive dialogue](docs/cases.md#dialogue) | Three browser performances of the same script supported branching, interruption, saving and restoring. The repository includes a timing example for this kind of scene. |

## One front view · GPT娘

[![GPT娘 looks right, turns, blinks, opens her mouth and returns to center.](docs/media/GPT.gif)](docs/media/GPT.mp4)

[Full-resolution clip](https://raw.githubusercontent.com/hxqqxh1234-alt/ANIMARE/main/docs/media/GPT.mp4) · [Still](docs/media/GPT.jpg) · [Case and rebuild results](docs/cases.md#gpt) · 4 s · 30 fps · silent

Only one front view was supplied for this trial. Watch the eyes move before the head follows. This is native playback of the accepted model with a modest turn. Hair and ribbon movement is keyed. The clip shows no webcam input or live hair physics.

## Try it locally

- **See the motion.** Unzip the repository and open the [Studio clip viewer](docs/studio.html) to step through the turn, zoom in and compare full-frame grades. Open the [turn lab](docs/index.html) to see why a silhouette moves differently from a fixed point. Both pages work offline.
- **Bring your own art.** Open the checkout in a coding environment with project skills. Follow the [setup guide](docs/build.md) and invoke [`$animare`](.agents/skills/animare/SKILL.md). Install PSD2Live and the optional native renderer separately. Layer boundaries and motion still require decisions for each drawing. Some poses may need extra artwork.
- **Revise an existing build.** Follow the [revision procedure](.agents/skills/animare/references/revision.md) to keep a baseline, limit an edit to one area, check protected regions and undo or redo a selection. A [hair repair behind a shoulder](docs/cases.md#revision) shows why the motion must match on both sides of the comparison.

| Run from the repository root | What to inspect |
| --- | --- |
| `python -B -m tools.split_example private/split` | [Compare the original, moved layers and backing](docs/layers.md). Install the [Python dependencies](requirements.txt) for the layer tools. |
| `python -B -m tools.strand_example private/ribbons` | [Check which strand carries a strip of colour, where its root attaches and what crosses in front](docs/layers.md#strands) |
| `python -B -m inspection.demo` | [Motions and expressions writing the same parameter](inspection/README.md) |
| `python -B -m dialogue.demo` | [Seeking and restoring a moment across dialogue branches](dialogue/README.md) |
| `node controls/demo.mjs` | [Strand contact, body gestures, tracking signals and mouth controls](controls/README.md) |
| `python -B beacon.py private/beacon` | Generate [a four-layer instrument](beacon.py) with Pillow. Follow the [build guide](docs/build.md) to reopen, export and play the rig. |

Explore the code · [Turn geometry](docs/engineering-notes.en.md) · [Attachment and image checks](docs/build.md#geometry) · [Editor adapter](turnrig/compiler.py) · [Native playback](turnrig/player.py) · [Scope and dependencies](docs/build.md#scope)

## Project status

ANIMARE stands for *A Natural-language Interface for Model Authoring, Rigging and Evaluation*. It is experimental. We have yet to test whether someone new to rigging can repeat the full workflow with unfamiliar artwork on another machine.

**Source is public for inspection. No open-source license has been granted.** The repository contains authoring tools, experiments and examples. The full local Studio and character projects remain private. Other characters appear in text only. Original art, separated layers, character models, tracking recordings, third-party source, SDKs and runtime binaries are excluded.

This is an independent project developed with AI assistance. GPT娘 is an unofficial character study. No affiliation with or endorsement by OpenAI, Live2D or other tool makers is implied.
