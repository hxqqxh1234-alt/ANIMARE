"""Pure clock operations on an immutable scene and JSON-compatible snapshots."""
import math


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _name(value):
    return isinstance(value, str) and bool(value.strip())


def validate(scene):
    """Check timing and exclusive ownership once when preparing a scene."""
    _require(_name(scene["id"]) and type(scene["revision"]) is int, "invalid scene identity")
    defaults = scene["defaults"]
    _require(all(_name(k) and _finite(v) for k, v in defaults.items()), "invalid defaults")
    _require(scene["common"] and scene["options"], "empty common path or options")
    paths = [scene["common"]]
    for key, option in scene["options"].items():
        _require(_name(key) and _name(option["result"]) and option["lines"], "invalid option")
        paths.append(option["lines"])
    ids = [line_id for path in paths for line_id in path]
    _require(all(_name(i) for i in ids) and len(set(ids)) == len(ids)
             and set(ids) == set(scene["lines"]), "each line must occur on exactly one path")
    for line in scene["lines"].values():
        duration = line["duration_ms"]
        _require(type(duration) is int and duration > 0 and isinstance(line["text"], str), "invalid line")
        ends = {}
        for track in line["tracks"]:
            channel, keys = track["channel"], track["keys"]
            _require(channel in defaults and _name(track["owner"]), "unknown channel or owner")
            _require(len(keys) >= 2, "a track needs at least two keys")
            previous = -1
            for ms, value in keys:
                _require(type(ms) is int and previous < ms <= duration and _finite(value), "invalid key")
                previous = ms
            _require(keys[0][0] >= ends.get(channel, 0), "overlap or out-of-order tracks on a channel")
            ends[channel] = keys[-1][0]


def _path(scene, option_id):
    if option_id is None:
        return scene["common"]
    _require(_name(option_id) and option_id in scene["options"], "unknown option")
    return scene["options"][option_id]["lines"]


def _state(scene, phase, option_id=None, line_id=None, ms=0, paused=False):
    result = scene["options"][option_id]["result"] if phase == "done" else None
    return dict(scene_id=scene["id"], revision=scene["revision"], phase=phase, option_id=option_id,
                line_id=line_id, line_ms=ms, paused=paused, result=result)


def entry(scene):
    return _state(scene, "line", line_id=scene["common"][0])


def seek(scene, line_id, ms=0, *, option_id=None):
    """A branch address requires its option. The last millisecond is duration - 1."""
    _require(line_id in _path(scene, option_id), "line is outside the selected path")
    _require(type(ms) is int and 0 <= ms < scene["lines"][line_id]["duration_ms"], "invalid line offset")
    return _state(scene, "line", option_id, line_id, ms)


def choose(scene, state, option_id):
    _require(state == _state(scene, "choice"), "answer only at the choice")
    _require(option_id is not None, "missing option")
    return _state(scene, "line", option_id, _path(scene, option_id)[0])


def pause(state):
    return state | {"paused": state["phase"] == "line"}


def resume(state):
    return state | {"paused": False}


def advance(scene, state, delta_ms):
    """Consume whole milliseconds, discarding excess time at a choice or ending."""
    _require(type(delta_ms) is int and delta_ms >= 0, "expected a nonnegative integer step")
    if not delta_ms or state["phase"] != "line" or state["paused"]:
        return state
    option_id = state["option_id"]
    sequence = _path(scene, option_id)
    elapsed = state["line_ms"] + delta_ms
    for line_id in sequence[sequence.index(state["line_id"]):]:
        duration = scene["lines"][line_id]["duration_ms"]
        if elapsed < duration:
            return _state(scene, "line", option_id, line_id, elapsed)
        elapsed -= duration
    return _state(scene, "choice") if option_id is None else _state(scene, "done", option_id)


def restore(scene, saved):
    """Rebuild the canonical cursor and reject inconsistent or stale save data."""
    _require(type(saved) is dict and saved.keys() == entry(scene).keys(), "unexpected save fields")
    _require(type(saved["revision"]) is int and type(saved["line_ms"]) is int
             and type(saved["paused"]) is bool, "invalid save types")
    phase, option_id = saved["phase"], saved["option_id"]
    if phase == "line":
        valid = seek(scene, saved["line_id"], saved["line_ms"], option_id=option_id)
        if saved["paused"]:
            valid = pause(valid)
    elif phase == "choice":
        valid = _state(scene, "choice")
    elif phase == "done" and option_id is not None:
        _path(scene, option_id)
        valid = _state(scene, "done", option_id)
    else:
        raise ValueError("unknown phase or missing option")
    _require(valid == saved, "wrong scene, revision, path or result")
    return valid


def _value(keys, ms):
    a, x = keys[0]
    for b, y in keys[1:]:
        if ms < b:
            t = (ms - a) / (b - a)
            return (1 - t) * x + t * y
        a, x = b, y
    raise ValueError("time outside track")


def sample(scene, state):
    """Replace the entire output, including channels released by a jump."""
    frame = dict(values=scene["defaults"].copy(), owners={}, caption="")
    if state["phase"] != "line":
        return frame
    line, ms = scene["lines"][state["line_id"]], state["line_ms"]
    frame["caption"] = line["text"]
    for track in line["tracks"]:
        keys = track["keys"]
        if keys[0][0] <= ms < keys[-1][0]:
            channel = track["channel"]
            frame["owners"][channel] = track["owner"]
            frame["values"][channel] = _value(keys, ms)
    return frame
