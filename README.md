# ANIMARE

[简体中文](README.zh-CN.md) · [Download ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip) · [Build guide](docs/build.md) · [Case notes](docs/cases.md)

**Start with an illustration. Direct a rig through conversation.** ANIMARE is an experimental workflow for making editable Live2D® portraits with a coding agent. You supply the art, describe the performance and judge the result.

[![GPT, an unofficial portrait, looks right, blinks, speaks and returns to center. Four seconds of rendered model playback.](docs/media/GPT.gif)](docs/media/GPT.mp4)

**GPT** · [Full-resolution clip](https://raw.githubusercontent.com/hxqqxh1234-alt/ANIMARE/main/docs/media/GPT.mp4) · [Still](docs/media/GPT.jpg) · 4 s · 30 fps · silent

This excerpt comes from a working model made with a single front view. Watch where the eyes move just before the head follows. The artist supplied no side views for this trial. The turn is deliberately modest. Hair and ribbon motion in this clip is animated by curves. No live hair physics or face capture is shown.

## What can I try?

| You have | Start here |
| --- | --- |
| A browser | Unzip the repository and open [`docs/studio.html`](docs/studio.html). Step through the right turn, compare lighting, or zoom in. [`docs/index.html`](docs/index.html) opens the geometry lab. Both run offline. |
| Python 3.10+ | Run `python -B -m inspection.demo` to find conflicting parameter writers, or `python -B -m dialogue.demo` to seek through a branching performance. Both use the standard library. |
| Python and Pillow | Run `python -B beacon.py private/beacon`, then `python -B -m turnrig verify private/beacon/v01/input`. This generates a four-layer test instrument and checks its portable input. |
| An agent and your own art | Open the checkout in a skills-aware coding environment. Use the [project skill](.agents/skills/animare/SKILL.md) with the [local tools](docs/build.md). The editor and optional renderer are separate installs. |
| Node.js | Run `node controls/demo.mjs` for [motion, contact, tracking and speech controls](controls/README.md). |

> Use $animare with the portrait I attached. Make a small right turn, blink and return to center. Keep the original. Show me a matched comparison before we widen the turn.

The project skill gives the agent a production and revision procedure. The agent still has to decide where layers separate, reconstruct newly visible surfaces, write the drawing-specific rig and inspect the result. Missing evidence can call for more artwork. There is no general one-click converter here.

## What is reproducible?

A synthetic instrument in [Beacon](beacon.py) exercises a nested rig, mask, opacity, expression and motion. The integration test reopens the project, checks its runtime files, measures a **224 px** horizontal sweep and **36 px** lift, then decodes 120 frames when FFmpeg is available.

For GPT, the public toolchain was tested locally on the **existing authored inputs**. Reopening the new build reproduced all 11 of its runtime files. Against the earlier accepted build, 10 of 11 matched byte for byte. The compiled model differed. The same 16 parameters read back identically through 420 frames. [See the pixel comparisons, failures, time accounting and limits.](docs/cases.md#gpt)

A new operator taking unfamiliar artwork all the way through production remains an open test. This repository publishes the tooling and small examples. The only character media are a finished excerpt and previews of GPT. All other case notes are text only.

## Explore the implementation

- [Authoring and recovery](docs/build.md) · [Rig validation](turnrig/model.py) · [Portable inputs](turnrig/bundle.py) · [Editor adapter](turnrig/compiler.py) · [Playback](turnrig/player.py)
- [Ear, neck and hair attachment](docs/build.md#geometry) · [Image comparison](turnrig/review.py) · [Runtime inspection](inspection/README.md)
- [Portrait Turn Lab](docs/engineering-notes.en.md) explains why a contour moves differently from a fixed landmark and how to correct a half-turn without disturbing its endpoints.
- [Control experiments](controls/README.md) · [Dialogue clock](dialogue/README.md) · [What changed between cases](docs/cases.md#development-notes)

## Project status

ANIMARE stands for *A Natural-language Interface for Model Authoring, Rigging and Evaluation*. It is an independent, AI-assisted experiment. GPT is an unofficial personification. No affiliation or endorsement by OpenAI, Live2D or other tool makers is implied.

The source is public for inspection. **No open-source license has been granted.** No third-party source code, SDK, runtime binary, original illustration, separated artwork, character model or tracking recording is included. See [scope and dependencies](docs/build.md#scope) for the boundary between the implementation and external tools.
