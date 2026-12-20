# ANIMARE

**A Natural-language Interface for Model Authoring, Rigging and Evaluation**

[简体中文](README.zh-CN.md) · [Engineering notes](docs/engineering-notes.en.md) · [Download the experiment](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip)

**Experimental preview.** ANIMARE explores how someone without rigging experience could turn one illustration into a controllable Live2D® character through a conversation with GPT. The workflow may need additional views, art edits, specialist tools and human review. Independent end-to-end reproduction is still unverified.

The first public component, **Portrait Turn Lab**, tests one part of that workflow. It runs offline on synthetic geometry. It has no chat interface, image import or model exporter.

## Can we fix the middle of a turn without changing the ends?

A portrait can look right facing forward and at full turn, yet look flat halfway through. If a new drawing tells us where the features should land at that angle, how can we use that information while preserving the poses that already work?

The lab fits a correction to 16 observations at the midpoint of one side. The nine points below were kept out of the fit. Orange rings mark their targets. Blue dots show where the grid puts them.

![At half turn, the blue dots move closer to the orange rings after fitting. Both panels use the same scale.](docs/comparison.svg)

## Try it

1. Download and extract the [ZIP](https://github.com/hxqqxh1234-alt/ANIMARE/archive/refs/heads/main.zip). Open `docs/index.html` in a browser. The page is self-contained and includes English and Chinese.
2. Compare **Halfway** with **Front**, **Other side** and **End**. The correction peaks halfway. At the protected poses both grids coincide.
3. In the cross-section experiment, turn the section to 60°. Check which point makes the right edge and where the original marker went.

To reproduce the numbers with Python 3.10 or newer, run these commands from the repository root. Only the standard library is needed.

```sh
python -B -m unittest discover -s tests -v
python -B demo.py
```

The tests rebuild both display files in a temporary directory and compare their bytes with the checked-in versions. The second command regenerates those files in `docs/`.

| Turn progress on the fitted side | Baseline RMS | Corrected RMS |
| ---: | ---: | ---: |
| 0.25 | 3.7456% | 0.2050% |
| 0.50 | 6.0811% | 0.4462% |
| 0.75 | 3.0957% | 0.5433% |

RMS is the root mean square of the nine 2D distances, as a percentage of the initial grid width. The 41 poses define 40 linear intervals. Their minimum signed corner area ratio after correction is **0.645286**. The observations and probes share one synthetic field. These numbers measure interpolation in this example only. They tell us nothing about viewer preference or success rates on new characters.

## What the code does

- [`turnlab.py`](turnlab.py) transfers observations through nested grids, fits regularized offsets and checks for folds between poses. It also distinguishes a tracked point from a changing silhouette.
- [`demo.py`](demo.py) generates the reference motion, fits the correction and builds the [offline viewer](docs/index.html) from [its template](viewer.html.in).
- [Tests](tests/test_turnlab.py) include a grid with two valid endpoints that flips partway through the motion.
- [Engineering notes](docs/engineering-notes.en.md) explain how these problems arose, show a small Python example and outline a test on new artwork.

## Scope and status

The implementation was written specifically for this experiment with AI assistance. It uses established mathematical methods. The repository contains no character artwork, production rigs, editor integrations, third-party source code or runtimes. ANIMARE is an independent project.

The source is public for inspection. **No open-source license has been granted.**
