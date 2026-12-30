"""Make matched static poses from replay.py. Reset only the named physics outputs, keeping solved descendants."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from flow import BRIDGE, current, read, render, require, sha, write_new
from turnrig.bundle import local_file


def channels(spec, settings):
    """Keep direct control users distinct from downstream solvers."""
    result = {}
    for index, group in enumerate(settings):
        for output in group["Output"]:
            pid = output["Destination"]["Id"]
            require(pid in spec["parameters"], f"Unknown output {pid}")
            require(pid not in result, f"Shared physics output, review writers first: {pid}")
            result[pid] = dict(group=group["Id"], order=index, controls=[], opacity=[], downstream=[])
    require(result, "No physical outputs")
    for index, group in enumerate(settings):
        for source in group["Input"]:
            pid = source["Source"]["Id"]
            if pid in result:
                result[pid]["downstream"].append(dict(group=group["Id"], order=index))
    for ctrl in spec["controls"]:
        for pid in ctrl["forms"][0]["key"]:
            if pid in result:
                result[pid]["controls"].append(ctrl["id"])
    for layer, track in spec["opacity"].items():
        for pid in track[0]["key"]:
            if pid in result:
                result[pid]["opacity"].append(layer)
    return result


def pairs(params, rows, outputs, frames, mute=None):
    reset = list(outputs if mute is None else mute)
    require(reset and len(set(reset)) == len(reset) and set(reset) <= outputs.keys(),
            "Choose distinct physics output IDs only")
    require(frames and len(set(frames)) == len(frames), "Choose distinct frame indices")
    poses = {}
    for i in frames:
        require(type(i) is int and 0 <= i < len(rows), f"Frame outside replay: {i}")
        original = rows[i]
        require(original.keys() == params.keys(), "Parameter set differs from replay")
        for pid, v in original.items():
            p = params[pid]
            require(type(v) in (int, float) and math.isfinite(v) and p["min"] <= v <= p["max"],
                    f"Unexpected value for {pid} in frame {i}")
        poses[f"f{i:06d}_live"] = original.copy()
        poses[f"f{i:06d}_reset"] = original | {k: params[k]["default"] for k in reset}
    return poses


def probe(case, playback, dest, frames, mute=None, size=None):
    case, playback, dest = case.resolve(), playback.resolve(), dest.resolve()
    payload = playback.read_bytes()
    clip = json.loads(payload)
    version = clip["selected"]["version"]
    build = current(case, version)
    require(all(build[k] == clip["selected"][k] for k in ("model", "input", "receipt")),
            "Replay belongs to a different build")
    model = case / build["model"]
    refs = read(model)["FileReferences"]
    motions = refs.get("Motions", {}).get(clip["group"], [])
    require(0 <= clip["index"] < len(motions), "Motion group/index missing")
    motion = local_file(model.parent, motions[clip["index"]]["File"])
    require(BRIDGE and BRIDGE.is_file(), 'Set ANIMARE_RENDERER to a trusted renderer library.')
    require(sha(motion) == clip["motion"] and sha(BRIDGE) == clip["renderer"], "Motion or renderer changed")
    rows = clip["rows"]
    require(clip["advanceFirst"] is True and len(rows) == clip["decoded"] and len(rows) > 1
            and 1 <= clip["fps"] <= 240 and all(isinstance(r, dict) for r in rows),
            "Expected complete replay.py rows")
    require("Physics" in refs, "No runtime physics file")
    physics = read(local_file(model.parent, refs["Physics"]))
    spec = read(case / version / "input/poses.json")
    params = spec["parameters"]
    require(all(r.keys() == params.keys() for r in rows), "Parameter set differs from replay")
    outs = channels(spec, physics["PhysicsSettings"])
    action = {c["Id"] for c in read(motion)["Curves"] if c["Target"] == "Parameter"}
    require(not action.intersection(outs), f"Motion also writes physics: {sorted(action.intersection(outs))}")
    for pid, info in outs.items():
        vals = [r[pid] for r in rows]
        require(all(type(v) in (int, float) and math.isfinite(v) and
                    params[pid]["min"] <= v <= params[pid]["max"] for v in vals), f"Bad readback: {pid}")
        info["range"] = [min(vals), max(vals)]
        info["rangeFrames"] = [vals.index(v) for v in info["range"]]
        require(info["range"] == clip["spans"][pid], f"Replay spans differ: {pid}")
        rest = params[pid]["default"]
        info["largestDepartureFrame"] = (None if info["range"] == [rest, rest] else
                                         max(range(len(rows)), key=lambda i: abs(vals[i]-rest)))
    # The other files are not running in replay.py. Report possible conflicts separately.
    possible = {}
    for exp in refs.get("Expressions", []):
        entries = read(local_file(model.parent, exp["File"]))["Parameters"]
        overlap = sorted(outs.keys() & {e["Id"] for e in entries})
        if overlap:
            possible[exp["File"]] = overlap
    receipt = read(case / version / "build/receipt.json")
    for file in receipt["files"]:
        if file.endswith(".vtube.json"):
            settings = read(local_file(model.parent, file)).get("ParameterSettings", [])
            overlap = sorted(outs.keys() & {v.get("OutputLive2D") for v in settings})
            if overlap:
                possible[file] = overlap
    selected = list(outs) if mute is None else mute
    poses = pairs(params, rows, outs, frames, selected)
    report = dict(version=version, receipt=build["receipt"], playback=hashlib.sha256(payload).hexdigest(),
                  fps=clip["fps"], physicsFps=physics.get("Meta", {}).get("Fps"), potentialWriters=possible,
                  group=clip["group"], frames=frames, reset=selected, outputs=outs,
                  scope="Static readback pairs. Downstream values retained. No new solve or tracking check.")
    require(size is None or 16 <= size <= 4096, "Invalid square render size")
    if dest.is_relative_to(case):
        require(dest != case, "Use a new directory")
        top = case / dest.relative_to(case).parts[0]
        require(not (top / "input").exists() and not (top / "build").exists(),
                "Write evidence outside the version")
    dest.mkdir(parents=True, exist_ok=False)
    write_new(dest / "poses.json", poses)
    write_new(dest / "pairs.json", report)
    if size is not None:
        render(case, version, dest / "frames", dest / "poses.json", size)
    return dict(version=version, pairs=len(frames), reset=selected, rendered=size is not None,
                potentialWriters=possible)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case", type=Path)
    cli.add_argument("playback", type=Path, help="playback.json from replay.py")
    cli.add_argument("dest", type=Path, help="new output directory")
    cli.add_argument("--frames", type=int, nargs="+", required=True, help="zero-based replay indices")
    cli.add_argument("--mute", nargs="+", help="physical output IDs, default all")
    cli.add_argument("--size", type=int, help="also render these pairs as square PNGs")
    try:
        print(json.dumps(probe(**vars(cli.parse_args())), ensure_ascii=False))
    except (OSError, KeyError, ValueError, TypeError, RuntimeError, IndexError) as exc:
        cli.error(str(exc))
