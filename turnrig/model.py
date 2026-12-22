"""Small, backend-neutral pose tables. Coordinates are in design units, positive y down."""
from __future__ import annotations

from decimal import Decimal
import itertools
import json
import math
from pathlib import Path
import re


def require(condition, why):
    if not condition:
        raise ValueError(why)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


# Preserve quoted strings, including escaped quotes. An observed motion reader
# rejected exponent notation, even though that notation is valid JSON.
_NUMBER_OR_STRING = re.compile(r'"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?[eE][+-]?\d+')


def _plain(token):
    value = token.group()
    return value if value[0] == '"' else format(Decimal(value), "f")


def write_json(path, value, *, pretty=False):
    # A second failure in 3.6.7 occurred on a compact table even with
    # exponent-free numbers. Use the indented form on every motion write.
    is_motion = Path(path).name.lower().endswith(".motion3.json")
    pretty = pretty or is_motion
    text = json.dumps(value, ensure_ascii=False, allow_nan=False,
                      indent=2 if pretty else None, separators=None if pretty else (",", ":"))
    if is_motion:
        text = _NUMBER_OR_STRING.sub(_plain, text)
    # Match the established Windows model descriptor bytes across platforms.
    eol = "\r\n" if Path(path).name.lower().endswith(".model3.json") else "\n"
    Path(path).write_text(text + "\n", encoding="utf-8", newline=eol)


def _finite(*values):
    return all(type(value) in (int, float) and math.isfinite(value) for value in values)


def _identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,95}", value),
            f"invalid identifier: {value!r}")


def positions(rect, cols, rows):
    x, y, w, h = rect
    require(_finite(*rect) and w > 0 and h > 0, "invalid warp rectangle")
    require(all(type(n) is int and 1 <= n <= 32 for n in (cols, rows)), "bad grid dimensions")
    return [(x + i*w/cols, y + j*h/rows) for j in range(rows+1) for i in range(cols+1)]


def minimum_area(points, cols, rows):
    """Smallest oriented double area under either triangulation of each quad."""
    require(len(points) == (cols+1)*(rows+1), "incorrect vertex count")
    result = math.inf
    for j in range(rows):
        for i in range(cols):
            k = j*(cols+1) + i
            ring = [points[n] for n in (k, k+1, k+cols+2, k+cols+1)]
            for n, (x, y) in enumerate(ring):
                a, b = ring[(n+1) % 4]
                c, d = ring[n-1]
                result = min(result, (a-x)*(d-y) - (b-y)*(c-x))
    return result


class Plan:
    """Author parent controls first. Scale converts design units to layout pixels."""

    def __init__(self, name, scale=1):
        self.scalp = None
        self.spec = dict(schema=1, name=name, scale=scale, parameters={}, controls=[],
                         clips={}, opacity={}, physics=[], expressions=[], settings={})

    def param(self, name, low, high, default=0, label=None):
        params = self.spec["parameters"]
        require(name not in params, "duplicate parameter: " + name)
        params[name] = dict(min=low, max=high, default=default, name=label or name)

    def rotate(self, name, layers, pivot, param, keys):
        self.spec["controls"].append(dict(id=name, kind="rotation", layers=list(layers),
            pivot=list(pivot), forms=[dict(key={param: v}, angle=a) for v, a in keys]))

    def warp(self, name, layers, rect, steps, axes, transform):
        cols, rows = steps
        grid = positions(rect, cols, rows)
        forms = []
        for values in itertools.product(*axes.values()):
            key = dict(zip(axes, values, strict=True))
            offsets = []
            for x, y in grid:
                u, v = transform(x, y, **key)
                offsets.append([round(float(u-x), 6), round(float(v-y), 6)])
            forms.append(dict(key=key, offsets=offsets))
        self.spec["controls"].append(dict(id=name, kind="warp", layers=list(layers),
            rect=list(rect), cols=cols, rows=rows, forms=forms))
        if self.scalp is not None:
            self.scalp.bind(self.spec)

    def opacity(self, layers, param, keys):
        track = [dict(key={param: v}, opacity=a) for v, a in keys]
        for target in layers:
            require(target not in self.spec["opacity"], "duplicate opacity: " + target)
            self.spec["opacity"][target] = track


def _domain(forms, params, label):
    require(forms and forms[0]["key"], f"empty control: {label}")
    names = tuple(forms[0]["key"])
    require(set(names) <= params.keys(), f"unknown parameter on {label}")
    samples = set()
    for row in forms:
        key = row["key"]
        require(key.keys() == set(names) and _finite(*key.values()), f"inconsistent axes on {label}")
        point = tuple(key[k] for k in names)
        require(point not in samples, f"duplicate key on {label}")
        samples.add(point)
    expected = 1
    for name, seq in zip(names, zip(*samples), strict=True):
        p = params[name]
        values = set(seq)
        require(p["min"] <= min(values) and max(values) <= p["max"]
                and p["default"] in values, f"check range and default of {name} on {label}")
        expected *= len(values)
    require(len(samples) == expected, f"missing key combination on {label}")


def _warp_ratio(control):
    cols, rows = control["cols"], control["rows"]
    base = positions(control["rect"], cols, rows)
    area = control["rect"][2] * control["rect"][3] / (cols*rows)
    lowest = math.inf
    for form in control["forms"]:
        offsets = form["offsets"]
        require(len(offsets) == len(base) and all(len(p) == 2 and _finite(*p) for p in offsets),
                f"invalid offsets on {control['id']}")
        moved = [(x+u, y+v) for (x, y), (u, v) in zip(base, offsets)]
        lowest = min(lowest, minimum_area(moved, cols, rows) / area)
    require(lowest > 0, f"folded keyform on {control['id']}")
    return round(lowest, 8)


def validate(spec, layout):
    """Check design geometry, not the renderer or every interpolated pose."""
    require(layout.get("format") == "psd2live-layout" and layout.get("version") == 1, "unknown layout")
    require(spec["schema"] == 1 and _finite(spec["scale"]) and spec["scale"] > 0, "invalid plan")
    _identifier(spec["name"])
    names = [layer["name"] for layer in layout["layers"]]
    require(names and all(isinstance(k, str) and k for k in names)
            and len(set(names)) == len(names), "expected unique layer names")
    params = spec["parameters"]
    for key, p in params.items():
        _identifier(key)
        require(_finite(p["min"], p["default"], p["max"]) and p["min"] < p["max"]
                and p["min"] <= p["default"] <= p["max"], f"invalid parameter interval: {key}")
    parents = dict.fromkeys(names)
    ratios, used = {}, set()
    count = 0
    for c in spec["controls"]:
        label, group = c["id"], c["layers"]
        _identifier(label)
        require(label not in used, f"duplicate control: {label}")
        used.add(label)
        require(0 < len(set(group)) == len(group) <= 64 and set(group) <= parents.keys(),
                f"unknown, duplicate or missing layer on {label}")
        require(len({parents[k] for k in group}) == 1, f"mixed parents on {label}")
        parents.update(dict.fromkeys(group, label))
        _domain(c["forms"], params, label)
        count += len(c["forms"])
        if c["kind"] == "warp":
            ratios[label] = _warp_ratio(c)
        else:
            require(c["kind"] == "rotation" and len(c["pivot"]) == 2 and _finite(*c["pivot"])
                    and all(_finite(f["angle"]) for f in c["forms"]), f"invalid rotation: {label}")
    for target, mask in spec["clips"].items():
        require(target in parents and mask in parents and target != mask, f"invalid clip on {target}")
        seen = {target}
        while mask in spec["clips"]:
            require(mask not in seen, f"cyclic mask on {target}")
            seen.add(mask)
            mask = spec["clips"][mask]
    for layer, track in spec["opacity"].items():
        require(layer in parents, f"unknown layer: {layer}")
        _domain(track, params, layer)
        require(all(_finite(f["opacity"]) and 0 <= f["opacity"] <= 1 for f in track),
                f"invalid opacity on {layer}")
    expression_ids = set()
    for exp in spec["expressions"]:
        _identifier(exp["id"])
        require(exp["id"].lower() not in expression_ids, "duplicate expression")
        expression_ids.add(exp["id"].lower())
        for entry in exp["entries"]:
            require(entry["parameter"] in params and _finite(entry["value"]), "invalid expression")
    return dict(layers=len(names), parameters=len(params), controls=len(used), keyforms=count,
                masks=len(spec["clips"]), minimum_area_ratio=ratios)
