# Diagnosing a turn that looks flat

[Home](../README.md) · [简体中文](engineering-notes.md) · [Offline viewer](index.html)

Two failures led to this experiment. In one turn, the eyes and mouth slid sideways while the chin barely moved. In another, every grid moved cleanly but the face still looked flat. Both rigs played back. They needed different tests.

## Separate the explanations

| Hypothesis | Hold fixed | Check |
| --- | --- | --- |
| Body motion distorts the face | All inputs except the shoulders and neck | Remove global translation and compare features against the outline. |
| More key poses will fix the middle | Front and both endpoints | Compare the interpolated shape with a separate half-turn drawing. Does the missing information concern timing or shape? |
| More painted detail adds depth | Structure, camera and motion | Compare the same correction with and without the extra artwork. |
| Valid endpoints guarantee a valid transition | Each endpoint | Find the smallest signed area between poses. |
| A different gaze means the socket has moved | Head and eyelids | Sweep gaze separately and track the eye corners and pupil centers independently. |

We began using more views as shape references. Align the drawings on features unaffected by the turn, then inspect the far outline, near cheek, eye sockets and occlusions. A single side is enough to test whether those observations help. The value of adding new pixels can be tested separately.

## A fixed landmark and a moving silhouette

For a cross-section viewed from above, a fixed point projects to `x cos θ + z sin θ`. The right contour is the maximum projected coordinate over all points. Even with smooth motion, the point providing that maximum can change.

In [the demo](../demo.py), point 0 starts on the right edge of a 24-point ellipse. At 60° its projection is 0.50, while point 4 forms the edge at 0.82. Moving the original marker to match the contour would introduce a spurious displacement of 0.32.

A real portrait also has occlusion. Record a hidden earlobe as unavailable. Counting it as a perfect match would bias the result. The simple cross-section has no visibility solver.

## Pass an observation through a child grid

[`Grid`](../turnlab.py) uses a normalized plane with the origin at the top left and positive y pointing down. Cell corners run from top left to top right to bottom right to bottom left. Samples outside the unit square are rejected. For local coordinates `u, v`, the four bilinear weights in row order are

```text
(1-u)(1-v)     u(1-v)
(1-u)v         uv
```

Each child node samples a location in its parent. Expand the two interpolation steps and sum coefficients for repeated parent nodes. The resulting row directly samples the parent grid. Treating the child coordinate as a parent coordinate would lose the mounting relationship.

```python
from turnlab import Grid, Mark, fit, middle_weight, move, sample

parent, child = Grid(4, 3), Grid(1, 1)
mount = ((.2, .2), (.8, .1), (.15, .6), (.78, .7))
row = parent.through(child, mount, (.4, .6))
original = parent.nodes()
offsets = fit(parent, [Mark(row, (.05, -.02))])
corrected = move(original, offsets, middle_weight(.5, 0., 1))
print(sample(original, row), sample(corrected, row))
```

## Fit the correction

Each row of A contains sampling weights. B contains target displacements, and each row of D is an unknown 2D node displacement. The solver minimizes

```text
||W(AD-B)||² + r²||D||² + s²||D₁D||² + b²||D₂D||²
```

The diagonal weights W multiply residuals before squaring. A positive ridge term r stabilizes underconstrained fits. D₁ takes first differences along rows and columns. D₂ takes second differences, so affine displacements have zero bending cost. Retune the penalties if the grid resolution or coordinate units change.

The implementation stacks all terms and uses Givens rotations for a dense QR solve with two right-hand sides. This is intended for small problems. Production-scale performance remains unmeasured.

## Preserve unaffected poses

Normalize yaw and pitch to [−1, 1]. Set `side` to −1 or +1, define `t = max(0, side × yaw)` and let `p` be pitch. Multiply the fitted offsets by

```text
w(t,p) = [4t(1-t)]² (1-p²)²
```

The correction vanishes at neutral, on the other side, at both horizontal endpoints and at full pitch. It peaks at the chosen midpoint with zero pitch. The synthetic reference has a slightly asymmetric time profile, so the quarter and three-quarter errors differ. Spatial holdouts share that field and cannot establish generalization to other characters.

## Check the whole linear interval

At each grid corner, let the two adjacent edges move as `A(t) = a + t·u` and `B(t) = b + t·v`. Their signed double area is

```text
q(t) = cross(a,b) + t [cross(u,b) + cross(a,v)] + t² cross(u,v)
```

Check all four corners to cover both diagonals. Evaluate both endpoints and any interior minimum. Divide by the corresponding rest area. In [one regression test](../tests/test_turnlab.py), a unit square ends with horizontal and vertical scales of −3 and −1. The endpoint determinants are 1 and 3. At t = 3/8 the determinant drops to −1/8.

The demo rejects an interval if the minimum ratio is below 0.05. That margin is specific to this normalized example. Evaluate endpoints from the actual edge vectors to reduce cancellation. Treat near-zero results cautiously.

This test covers local orientation under linear node motion. Curved interpolation, physics and nonlinear combinations require tests on their actual paths. Distant overlaps, texture stretch, missing artwork and visual quality need separate inspection.

## What a test on new artwork would require

This is a proposed evaluation of the full workflow. The published code covers the geometry experiment only.

1. Start from unseen artwork with permission to use it. Record the input, tool versions, protected poses and regions. Track time, conversations, new drawings, manual labels and retries separately.
2. Fix the body, gaze, expression, camera and motion. Keep a front-and-endpoint baseline. Add a structural correction from a new intermediate view on one side. If testing new painted detail, add it in a third variant with the same geometry.
3. Inspect withheld landmarks and angles, the cheek outline, eye sockets, far eyelid, hair occlusion and untouched side. Mark invisible points separately. Play identical sweeps in both directions and log stalls, sliding, folds and gaps. Randomize presentation order and allow a tie.
4. Count working runs, visual acceptance, manual rescues and failures separately. Repeat with new artwork, operators and environments. Revisions of one character count as one case.

## Provenance

The questions came from portrait rigging work. The solver, midpoint function, interval checks and synthetic data were written independently for this experiment using established mathematics. The lab runs without production assets, an editor or a runtime. See the separate [build guide](build.md) for the later authoring tools.
