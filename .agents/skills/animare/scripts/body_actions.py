"""Prepare local TurnRig body mappings and interruptible, body-only motion3 clips."""
from copy import deepcopy
from math import isfinite
from uuid import NAMESPACE_URL, uuid5

from turnrig.layercheck import drivers
from turnrig.model import require
import re
from turnrig.motion import motion


def _reserved(spec):
    physics = {o["parameter"] for g in spec["physics"] if g.get("enabled", True)
               for o in g["outputs"]}
    expressions = {e["parameter"] for item in spec["expressions"] for e in item["entries"]}
    return physics | expressions


def _mapped(spec, profile):
    if profile is None:
        return {}
    require(profile["Version"] == 1 and
            profile["FileReferences"]["Model"] == spec["name"] + ".model3.json",
            "VTS profile targets a different model")
    rows = profile["ParameterSettings"]
    result = {r["OutputLive2D"]: r for r in rows}
    require(len(result) == len(rows), "multiple mappings for one Live2D output")
    return result


def follow(spec, profile, *, turns, breath=None):
    """Add missing face-to-body and auto-breath rows. Keep existing calibrations."""
    result = deepcopy(profile)
    existing = _mapped(spec, result)
    active = set().union(*drivers(spec).values())
    reserved = _reserved(spec)
    jobs = dict(turns)
    if breath:
        require(breath in active - reserved and breath not in jobs, "breath needs a separate active axis")
        p = spec["parameters"][breath]
        jobs[breath] = ("", (0, 1), (p["min"], p["max"]), 0)
    for pid, (source, inputs, outputs, smoothing) in jobs.items():
        require(pid in active - reserved, "unavailable body axis: " + pid)
        require(source in ("FaceAngleX", "FaceAngleY", "FaceAngleZ", "FacePositionX",
                           "FacePositionY", "FacePositionZ") if pid != breath else not source,
                "expected a face input or automatic breath")
        p = spec["parameters"][pid]
        row = existing.get(pid)
        if row is None:
            lo, hi = inputs
            a, b = outputs
            row = dict(Folder="", Name=p.get("name", pid), Input=source,
                       InputRangeLower=lo, InputRangeUpper=hi, OutputRangeLower=a,
                       OutputRangeUpper=b, ClampInput=True, ClampOutput=True,
                       UseBlinking=False, UseBreathing=pid == breath, OutputLive2D=pid,
                       Smoothing=smoothing, Minimized=False)
            result["ParameterSettings"].append(row)
        require(row["Input"] == source and row["UseBreathing"] == (pid == breath)
                and not row.get("UseBlinking"), "conflicting body input: " + pid)
        require(type(row["Smoothing"]) is int and 0 <= row["Smoothing"] <= 100,
                "check smoothing: " + pid)
        lo, hi, a, b = (row[k] for k in ("InputRangeLower", "InputRangeUpper",
                                         "OutputRangeLower", "OutputRangeUpper"))
        require(all(type(v) in (int, float) and isfinite(v) for v in (lo, hi, a, b))
                and lo != hi and a != b and p["min"] <= min(a, b) <= max(a, b) <= p["max"],
                "check calibrated range: " + pid)
    return result


def _track(points, param, margin):
    """Frame-numbered extrema with explicit rest intervals at both ends."""
    rest = param["default"]
    require(len(points) >= 5 and points[0][0] == 0 and
            all(type(i) is int and type(v) in (int, float) and isfinite(v)
                and param["min"] <= v <= param["max"] for i, v in points),
            "invalid frame index or value")
    # The approach may overlap the fade-in. Finish returning to rest before fade-out.
    require(points[0][1] == points[1][1] == points[-2][1] == points[-1][1] == rest
            and points[-1][0] - points[-2][0] >= margin,
            "keep neutral at start and throughout the final fade")
    values = [rest]
    for (start, a), (end, b) in zip(points, points[1:]):
        require(end > start, "action keys must increase")
        for i in range(start + 1, end + 1):
            t = (i - start) / (end - start)
            v = b if i == end else a + (b - a) * t*t*(3 - 2*t)
            # The local native motion parser misreads scientific notation.
            value = 0 if abs(v) < .0001 and param["min"] <= 0 <= param["max"] else round(v, 6)
            require(not (0 < abs(value) < .0001) and param["min"] <= value <= param["max"],
                    "rescale action parameter for the native motion parser")
            values.append(value)
    require(min(values) < max(values), "action track has no movement")
    return values


def presets(spec, groups, actions, *, channels, profile=None, fps=60, fade=.12):
    """Return new motion groups, new clip files and a copy of the VTS profile.

    actions[group] = (display name, screen button or None, {axis: [(frame, value), ...]}).
    Channels are one mutually exclusive set. A new clip restores any pose left
    by an interrupted clip in this set. Never change an existing hotkey.
    """
    require(type(fps) is int and 1 <= fps <= 240 and type(fade) in (int, float) and
            (fade == 0 or .0001 <= fade <= 10),
            "invalid preset timing")
    require(actions, "no body actions")
    cfg = deepcopy(profile)
    busy = set(_mapped(spec, cfg)) | _reserved(spec)
    active = set().union(*drivers(spec).values())
    allowed = set(channels)
    require(allowed <= active - busy, "action axes missing, inactive, or already driven: "
            + str(sorted(allowed - (active - busy))))
    require(allowed and allowed == set().union(*(set(keys) for _, _, keys in actions.values())),
            "declare exactly the channels used across this set of actions")
    for name in allowed:
        rest = spec["parameters"][name]["default"]
        require(round(rest, 6) == rest and (rest == 0 or abs(rest) >= .0001),
                "rescale neutral to a representable value: " + name)
    result, clips = deepcopy(groups), {}
    taken = {row["File"].casefold() for rows in result.values() for row in rows}
    hotkeys = cfg["Hotkeys"] if cfg is not None else []
    for group, (label, slot, keys) in actions.items():
        require(isinstance(group, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", group) and group.casefold() not in {g.casefold() for g in result},
                "invalid or duplicate action group: " + group)
        filename = group + ".motion3.json"
        require(filename.casefold() not in taken, "motion filename already used: " + filename)
        require(keys, "empty action: " + group)
        tracks = {k: _track(v, spec["parameters"][k], max(1, fade*fps)) for k, v in keys.items()}
        require(len({len(v) for v in tracks.values()}) == 1, "align track durations: " + group)
        neutral = {k: spec["parameters"][k]["default"] for k in sorted(allowed - keys.keys())}
        frames = [dict(zip(tracks, row)) | neutral for row in zip(*tracks.values())]
        clips[filename] = motion(frames, fps, spec["parameters"], fade=fade)
        result[group] = [dict(File=filename, FadeInTime=fade, FadeOutTime=fade)]
        if slot is None:
            continue
        require(cfg is not None and type(slot) is int and 1 <= slot <= 8 and label.strip(),
                "screen button requires a VTS profile, label and slot 1..8")
        uid = uuid5(NAMESPACE_URL, cfg["ModelID"] + "/" + group).hex
        require(all(h.get("Triggers", {}).get("ScreenButton") != slot and h.get("HotkeyID") != uid
                    and (h.get("File") or "").casefold() != filename.casefold() for h in hotkeys),
                "existing shortcut or occupied screen button: " + group)
        hotkeys.append(dict(HotkeyID=uid, Name=label, Action="TriggerAnimation", File=filename,
                            Folder="", Triggers=dict(Trigger1="", Trigger2="", Trigger3="",
                                                     ScreenButton=slot),
                            IsGlobal=False, IsActive=True, Minimized=False, StopsOnLastFrame=False,
                            DeactivateAfterKeyTypedAfterMillis=-1, AutoCreated=False, FadeSecondsAmount=fade,
                            OnScreenHotkeyColor=dict(r=.82, g=.19, b=.26, a=1.)))
    return result, clips, cfg
