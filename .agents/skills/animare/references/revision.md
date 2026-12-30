# Focused revision and recovery

## Start from evidence

Read the original fingerprint and current local selection first. If a selection has never been made, pass the known version to `check`. A check alone leaves the pointer untouched. Reopening re-exports the saved project from disk and requires a trusted editor.

```powershell
$tool = '.agents/skills/animare/scripts'
$case = 'private/portrait'
python -B "$tool/flow.py" check $case
python -B "$tool/flow.py" check $case --version v01 --reopen
```

Pin the reported side, camera, background and moment. Distinguish missing paint, wrong layer order, a weak attachment, duplicate parameter writers, simulation and display sampling. For a cut beside an ear, compare the layer alone, the face and ear, then the foreground locks. For a shoulder gap, follow the cut edge through a turn and an abrupt stop. Keep the last accepted view and opposite side as controls.

## Protect the baseline

Copy the necessary editable inputs to a new version. Change the smallest region that addresses the cause. Freeze and build again using [production](production.md). If only reproducing, a copied verified `input/` is sufficient. Reuse the same pose file, output size, clock, physics settings and frame numbering. Compare `frames.json`, `playback.json` and actual images. Make a new directory for each capture. Report what moved and what remained unchanged. Avoid claiming a fix from a score alone.

Use only the command corresponding to the chosen action. The following commands demonstrate the earlier selection workflow. A new production selection also needs `--physics-qc` and, where a turn review is required, `--turn-qc`. Use [the reviewed evidence for that exact version](../../../../docs/motion.md). An edited frame, stale review or changed input calls for a fresh check.

```powershell
python -B "$tool/flow.py" select $case v01 --note "Initial verified build"
python -B "$tool/flow.py" select $case v02 --note "Corrected overlap"
python -B "$tool/flow.py" undo $case
python -B "$tool/flow.py" redo $case
```

Selecting another version after an undo replaces the redo branch of the pointer. All on-disk version folders remain. A missing or changed selected receipt stops recovery. Restore the exact saved copy or create a new version. If the build failed before a receipt existed, preserve it and copy the verified inputs into a fresh version. If only rendering failed, retry in a fresh evidence directory using the same build. Never substitute a similarly named drawing. Do not infer that changing the pointer has modified any player installation.
