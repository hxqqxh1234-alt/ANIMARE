"""Inspect model3 declarations and direct writers without starting a runtime."""
import argparse
import hashlib
import json
import math
import ntpath
from pathlib import Path, PureWindowsPath
import zlib

EXIT = {"declared": 0, "degraded": 1, "static_only": 1, "blocked": 2}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def mapping(value):
    check(isinstance(value, dict), "expected object")
    return value


def array(value):
    check(isinstance(value, list), "expected array")
    return value


def name(value):
    check(isinstance(value, str) and value.strip() == value and value and value.isprintable(),
          "expected nonempty name")
    return value


def number(value):
    check(type(value) in (int, float) and math.isfinite(value), "expected finite number")
    return value


def unique(items):
    result = {}
    for key, value in items:
        check(key not in result, f"duplicate key or ID {key}")
        result[key] = value
    return result


def decode(data):
    def invalid(token):
        raise ValueError(f"invalid number {token}")
    return mapping(json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique,
                              parse_constant=invalid, parse_float=lambda s: number(float(s))))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_file(path, hashes, key):
    check(path.is_file(), "missing or non-regular file")
    data = path.read_bytes()
    signature = digest(data)
    check(hashes.setdefault(key, signature) == signature, f"changed during scan: {key}")
    check(data, "empty file")
    return data


def reserved(part):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def resource(root, ref):
    # Do not open absolute, drive-relative, stream or escaping references.
    ref = name(ref).replace("\\", "/")
    check(not PureWindowsPath(ref).anchor and ":" not in ref
          and all(p not in {"", ".", ".."} and not p.endswith((" ", ".")) and not reserved(p)
                  for p in ref.split("/")),
          "unsafe file reference")
    path = (root / ref).resolve()
    check(path.is_relative_to(root), "reference outside model directory")
    return path, ref


def check_png(data):
    """Structural check only. A complete chunk stream does not prove renderability."""
    check(data.startswith(b"\x89PNG\r\n\x1a\n"), "expected PNG signature")
    i, content = 8, False
    while i + 12 <= len(data):
        size = int.from_bytes(data[i:i+4], "big")
        end = i + 8 + size
        kind = data[i+4:i+8]
        check(end + 4 <= len(data) and zlib.crc32(data[i+4:end]) == int.from_bytes(data[end:end+4], "big"),
              "bad PNG chunk or CRC")
        if i == 8:
            check(kind == b"IHDR" and size == 13 and all(int.from_bytes(data[j:j+4], "big")
                  for j in (i+8, i+12)), "invalid PNG header")
        if kind == b"IDAT" and size:
            content = True
        i = end + 4
        if kind == b"IEND":
            check(content and i == len(data) and size == 0, "incomplete PNG")
            return
    raise ValueError("missing PNG end")


def curve(points):
    """Return endpoint statistics, never control-point or interpolated extrema."""
    pts = list(map(number, array(points)))
    check(len(pts) >= 5 and pts[0] >= 0, "short curve or negative start")
    times, values = [pts[0]], [pts[1]]
    i, count = 2, 1
    while i < len(pts):
        kind = pts[i]
        check(kind in (0, 1, 2, 3), f"unknown segment {kind}")
        n = 3 if kind == 1 else 1
        i += 1 + 2 * n
        check(i <= len(pts) and pts[i-2] > times[-1], "truncated or non-increasing curve")
        times.append(pts[i-2])
        values.append(pts[i-1])
        count += n
    return dict(endpoint_min=min(values), endpoint_max=max(values),
                first_max_s=times[values.index(max(values))]), len(times)-1, count


def fade(row):
    return {k: number(row[k]) for k in ("FadeInTime", "FadeOutTime") if k in row}


def motion(doc):
    check(doc.get("Version") == 3, "unsupported motion version")
    meta = mapping(doc["Meta"])
    duration = number(meta["Duration"])
    check(duration > 0 and number(meta["Fps"]) > 0 and type(meta["Loop"]) is bool, "invalid motion timing")
    tracks, segments, points = [], 0, 0
    for row in array(doc["Curves"]):
        pid = name(mapping(row)["Id"])
        # A Model target may write via LipSync/EyeBlink. Never count it as disjoint.
        check(row["Target"] == "Parameter", f"unsupported target {row['Target']} {pid}")
        stats, ns, np = curve(row["Segments"])
        check(row["Segments"][-2] <= duration + 1e-5, f"curve exceeds duration {pid}")
        segments += ns
        points += np
        tracks.append((pid, stats))
    declared = [meta["CurveCount"], meta["TotalSegmentCount"], meta["TotalPointCount"]]
    check(tracks and all(type(x) is int for x in declared) and declared == [len(tracks), segments, points],
          "motion counts mismatch")
    return dict(writes=unique(tracks), duration_s=duration, fps=meta["Fps"], loop=meta["Loop"], fade=fade(meta))


def expression(doc):
    check(doc.get("Type") == "Live2D Expression", "unexpected expression type")
    writes = []
    for item in array(doc["Parameters"]):
        pid = name(mapping(item)["Id"])
        check(item.get("Blend") in ("Overwrite", "Add", "Multiply"), f"unknown blend {pid}")
        writes.append((pid, dict(blend=item["Blend"], value=number(item["Value"]))))
    check(writes, "empty expression")
    return dict(writes=unique(writes), fade=fade(doc))


def physics(doc):
    def ids(settings, field):
        targets = [mapping(mapping(x)[field]) for x in array(settings)]
        check(targets and all(x["Target"] == "Parameter" for x in targets), "invalid physics target")
        return [name(x["Id"]) for x in targets]
    check(doc.get("Version") == 3 and array(doc["PhysicsSettings"]), "invalid physics settings")
    return unique((name(mapping(row)["Id"]), dict(reads=ids(row["Input"], "Source"),
                                                 writes=ids(row["Output"], "Destination")))
                  for row in doc["PhysicsSettings"])


def mappings(doc, model_name):
    """Keep output IDs and ranges only. Never copy the full client configuration."""
    check(mapping(doc["FileReferences"])["Model"] == model_name, "model name mismatch")
    outputs = []
    for row in array(doc["ParameterSettings"]):
        source = mapping(row)["Input"]
        if source != "" or row.get("UseBreathing") is not True:
            name(source)
        outputs.append(dict(output=name(row["OutputLive2D"]),
                            bounds=[number(row["OutputRangeLower"]), number(row["OutputRangeUpper"])]))
    return outputs


def editor(doc):
    rows = array(doc["parameters"])
    check(rows, "empty editor readback")
    return unique((name(mapping(row)["id"]), row) for row in rows)


def bounds(row):
    lo, hi, default = (number(row[k]) for k in ("min", "max", "default"))
    check(lo <= default <= hi and lo < hi, "invalid editor bounds")
    return dict(min=lo, max=hi, default=default, source="authoring.parameters")


def groups(doc):
    result = []
    for row in array(doc.get("Groups", [])):
        check(mapping(row)["Target"] == "Parameter", "unsupported group target")
        ids = list(map(name, array(row["Ids"])))
        check(ids and len(ids) == len(set(ids)), "empty or duplicate group ID")
        result.append((name(row["Name"]), ids))
    return unique(result)


class Audit:
    def __init__(self, model):
        self.root = model.parent.resolve()
        self.report = dict(schema="animare.inspection/1", model=model.name, status="declared",
                           files={}, inputs={}, issues=[], parameters={}, groups={}, mappings=None,
                           physics_status="unknown", physics={}, motions=[], expressions=[], pairs=[])

    def issue(self, code, source, detail, fatal=False):
        r = self.report
        r["issues"].append(dict(code=code, source=source, detail=detail))
        if fatal or r["status"] != "blocked":
            r["status"] = "blocked" if fatal else "degraded"

    def attempt(self, code, source, read, fatal=False):
        try:
            return read()
        except (ValueError, OSError, TypeError, KeyError, OverflowError, RuntimeError) as exc:
            detail = exc.strerror if isinstance(exc, OSError) else str(exc)
            self.issue(code, source, detail, fatal)
            return None

    def file(self, ref):
        path, key = resource(self.root, ref)
        return read_file(path, self.report["files"], key)

    def sidecar(self, path, key):
        return decode(read_file(Path(path), self.report["inputs"], key))

    def assets(self, refs):
        def moc():
            data = self.file(refs["Moc"])
            check(data.startswith(b"MOC3") and len(data) > 8, "invalid MOC3 header")

        def textures():
            names = array(refs["Textures"])
            check(names, "empty texture list")
            for index, ref in enumerate(names):
                self.attempt("texture", f"Textures[{index}]", lambda: check_png(self.file(ref)), True)

        def display():
            doc = decode(self.file(refs["DisplayInfo"]))
            ids = [name(mapping(i)["Id"]) for i in array(doc["Parameters"])]
            check(ids and len(set(ids)) == len(ids), "empty or duplicate display IDs")
            return set(ids)

        self.attempt("moc", "Moc", moc, True)
        self.attempt("textures", "Textures", textures, True)
        if "Physics" in refs:
            settings = self.attempt("physics", "Physics", lambda: physics(decode(self.file(refs["Physics"]))))
            self.report.update(physics_status="declared" if settings else "unreadable", physics=settings or {})
        else:
            self.report["physics_status"] = "absent"
        if "DisplayInfo" in refs:
            return self.attempt("display", "DisplayInfo", display)
        return None

    def clips(self, refs):
        def add(family, item, parser, **address):
            entries = self.report[family]
            key = f"{family}[{len(entries)}]"
            record = dict(file=None, writes=None, **address)
            entries.append(record)

            def load():
                if family == "expressions":
                    record["name"] = name(mapping(item)["Name"])
                record["file"] = name(mapping(item)["File"])
                record["model_fade"] = fade(item)
                record.update(parser(decode(self.file(record["file"]))))
            self.attempt("clip", key, load)

        def motions():
            for group, clips in mapping(refs.get("Motions", {})).items():
                if not isinstance(clips, list) or not clips:
                    self.issue("motion_group", group, "missing clip list")
                    continue
                for index, item in enumerate(clips):
                    add("motions", item, motion, group=name(group), index=index)

        def expressions():
            seen = set()
            for item in array(refs.get("Expressions", [])):
                add("expressions", item, expression)
                label = self.report["expressions"][-1].get("name")
                if label is not None:
                    if label in seen:
                        self.issue("duplicate_expression", label, "ambiguous expression name")
                    seen.add(label)

        self.attempt("motion_list", "Motions", motions)
        self.attempt("expression_list", "Expressions", expressions)
        for key in ("motions", "expressions"):
            if not self.report[key]:
                self.issue("no_" + key, self.report["model"], "no declared clips")
        for i, move in enumerate(self.report["motions"]):
            for j, expr in enumerate(self.report["expressions"]):
                shared = None
                if move["writes"] is not None and expr["writes"] is not None:
                    shared = sorted(move["writes"].keys() & expr["writes"].keys())
                self.report["pairs"].append(dict(motion=i, expression=j, shared_ids=shared))

    def catalogue(self, authoring, display, required, require_mapped):
        r = self.report
        rows, trust_ranges = None, True
        if authoring is None:
            self.issue("no_authoring", "authoring", "editor bounds unknown")
        else:
            doc = self.attempt("authoring", "authoring", lambda: self.sidecar(authoring, "authoring"))
            if doc is not None:
                rows = self.attempt("authoring", "authoring", lambda: editor(doc))
                if rows is not None and "validation" in doc:
                    meta = doc["validation"]
                    if not isinstance(meta, dict) or ("parameters" in meta and
                            (type(meta["parameters"]) is not int or meta["parameters"] != len(rows))):
                        self.issue("editor_count", "authoring", "unverified editor parameter count")
                        trust_ranges = False

        def param(pid):
            if pid not in r["parameters"]:
                row = (rows or {}).get(pid)
                rng = self.attempt("bounds", pid, lambda: bounds(row)) if row and trust_ranges else None
                r["parameters"][pid] = dict(editor=None if rows is None else row is not None,
                                            display=None if display is None else pid in display,
                                            range=rng, drivers=[], groups=[], physics_readers=[])
            return r["parameters"][pid]

        def write(pid, source, values=()):
            row = param(pid)
            row["drivers"].append(source)
            rng = row["range"]
            if rng and any(not rng["min"] <= v <= rng["max"] for v in values):
                self.issue("outside_editor", source, pid)

        for pid in sorted(set(rows or {}) | (display or set()) | required | require_mapped):
            param(pid)
        for group, ids in r["groups"].items():
            for pid in ids:
                param(pid)["groups"].append(group)
        for key, setting in r["physics"].items():
            for pid in setting["reads"]:
                param(pid)["physics_readers"].append(key)
            for pid in setting["writes"]:
                write(pid, f"physics:{key}")
        for i, item in enumerate(r["mappings"] or []):
            write(item["output"], f"mapping:{i}", item["bounds"])
        for i, move in enumerate(r["motions"]):
            for pid, spec in (move["writes"] or {}).items():
                write(pid, f"motions:{i}", (spec["endpoint_min"], spec["endpoint_max"]))
        for j, expr in enumerate(r["expressions"]):
            for pid, spec in (expr["writes"] or {}).items():
                # Add and Multiply specify operands, not final target values.
                values = [spec["value"]] if spec["blend"] == "Overwrite" else []
                write(pid, f"expressions:{j}", values)

        mapped = {m["output"] for m in r["mappings"] or []}
        for pid, row in r["parameters"].items():
            if row["editor"] is False:
                self.issue("not_in_editor", pid, "no exact ID in editor readback")
            if row["display"] is False:
                self.issue("not_in_display", pid, "no exact ID in display metadata")
            if pid in required and not row["drivers"]:
                self.issue("no_driver", pid, "no direct writer discovered")
            if pid in require_mapped and pid not in mapped:
                if r["mappings"] is None:
                    self.issue("mapping_unknown", pid, "no readable matching mapping list")
                else:
                    self.issue("not_mapped", pid, "no mapping to this exact output ID")
        if not r["parameters"]:
            self.issue("no_ids", r["model"], "no parameter declarations")

    def inspect(self, authoring, vts, required, require_mapped):
        r = self.report
        data = self.file(r["model"])
        if r["model"].lower().endswith(".png"):
            check_png(data)
            r["status"] = "static_only"
            return
        doc = decode(data)
        check(doc.get("Version") == 3, "expected model3 version 3")
        refs = mapping(doc["FileReferences"])
        display = self.assets(refs)
        r["groups"] = self.attempt("groups", "Groups", lambda: groups(doc)) or {}
        self.clips(refs)
        if vts is not None:
            r["mappings"] = self.attempt("vts", "vts", lambda: mappings(self.sidecar(vts, "vts"), r["model"]))
        self.catalogue(authoring, display, set(required), set(require_mapped))


def scan(model, authoring=None, vts=None, required=(), require_mapped=()):
    audit = Audit(Path(model))
    r = audit.report
    audit.attempt("model", r["model"], lambda: audit.inspect(authoring, vts, required, require_mapped), True)
    return r


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, help="model3.json or standalone PNG")
    parser.add_argument("--authoring", type=Path, help="same-build editor readback")
    parser.add_argument("--vts", type=Path, help="matching vtube.json")
    parser.add_argument("--require", action="append", default=[], metavar="ID", help="expect a direct writer")
    parser.add_argument("--require-mapped", action="append", default=[], metavar="ID", help="expect a client mapping")
    args = parser.parse_args()
    report = scan(args.model, args.authoring, args.vts, args.require, args.require_mapped)
    print(json.dumps(report, allow_nan=False, indent=2))
    return EXIT[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
