---
name: animare
description: "Use in ANIMARE to plan moving layers, check supplied art and hidden surfaces, author editable Live2D portraits, review turns, gestures and dynamics, compare Studio performances or roll back a revision. 单图拆件与补底、绑定、整头转向、动作与物理复核、演出编排、同帧返修和版本恢复。"
---

# ANIMARE · experimental

Act as the maker. Use the user's language. Let them describe the desired motion and judge the result. Inspect their illustration, write the image-specific layer and rig recipe, and use deterministic tools for checks and rebuilds. A single view leaves hidden surfaces uncertain.

- For a new portrait, follow [production](references/production.md). Work only from the user's explicit input. Keep the original intact. If it is missing, ask for it. Do not browse personal photo folders, upload materials, or substitute an example.
- For layer work, start with the [motion plan and review procedure](../../../docs/layers.md) ([中文](../../../docs/layers.zh-CN.md)). Test each switch on its own before combining it with others. Compare the real crops against the original and inspect what appears after motion and removal. For a static deliverable, return the editable layers, composite and review evidence at this point. For planning alone, stop after explaining the proposed cuts and unresolved boundaries.
- To verify the synthetic sample without an editor, run `python -B beacon.py private/beacon` and `python -B -m turnrig verify private/beacon/v01/input`. Beacon writes its own `source/` in the case root, a `stills.json` and the already frozen `v01/input/`. The group is `Test`. An input check cannot select or play a version until the build exists.
- For a new production with explicit part, turn and physics plans, see [motion checks](../../../docs/motion.md) ([中文](../../../docs/motion.zh-CN.md)). Estimate [relative travel](references/parts-plan.md) before painting. Check coverage and [warp transfer](references/turn-qc.md) on the supplied art. Use a small stop and a large reversal in each direction. Separate solver readings, visible displacement and a viewer's assessment.
- For synchronized comparison or a branching show, use [offline Studio](../../../studio/README.md) ([中文](../../../studio/README.zh-CN.md)). Keep exports private. Label source preview, native samples and actual replay separately.
- To revise, recover, compare or undo, follow [revision](references/revision.md). Start with the selected receipt and the reported frame. Preserve the last accepted version. Analysis requests stop at analysis.
- Work at the repository root. Run `python -B .agents/skills/animare/scripts/flow.py doctor`. Check the [toolchain](../../../docs/build.md) before building. Use a new folder in `private/` or outside the checkout. Only execute a trusted, explicitly configured editor or renderer.
- Separate a verified input, a reopened export, [real playback](scripts/replay.py), live tracking, and a person's visual verdict. Missing a tool limits the corresponding claim. Preserve completed work and the exact first failing step. Provide the next runnable check and a rollback point.
- Use [flow.py](scripts/flow.py) to select a version locally. A change of selection does not install it in a player. Installation, camera capture and publication need their own authorization.

For each significant change, leave a short local record of the source digest, version, assumptions, actual checks, rejected alternatives and next step. Never move production inputs, selection records, player files or runtime libraries into public source control.
