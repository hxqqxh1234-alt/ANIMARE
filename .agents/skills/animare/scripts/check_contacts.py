"""Read-only, sparse 2D motion review before cutting. See docs/motion.md."""
import argparse
import json
import math
from pathlib import Path


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def pair(x):
    if not isinstance(x, list) or len(x) != 2 or not all(map(number, x)):
        raise ValueError("expected two finite coordinates")
    return x


def labels(values, minimum=1):
    if (not isinstance(values, list) or len(values) < minimum
            or not all(isinstance(s, str) and s.strip() for s in values)
            or len(set(values)) != len(values)):
        raise ValueError("expected distinct, non-empty names")
    return values


def review(contact, poses):
    relation = contact["relation"]
    if relation not in ("continuous", "attached", "overlap", "crossing"):
        raise ValueError("unknown relation")
    front, behind = labels([contact["front"], contact["behind"]])
    result = dict(relation=relation, front=front, behind=behind)
    if relation == "crossing":
        result["strokes"] = labels(contact["strokes"], 2)
    if relation == "overlap":
        result.update(reveal=labels(contact["reveal"]), exclude=labels(contact["exclude"]))
    points = contact["points"]
    if not isinstance(points, list) or not points:
        raise ValueError("no samples")
    bounds = []
    worst = None
    xmin = xmax = ymin = ymax = 0
    for p in points:
        at = pair(p["at"])
        a, b = p["frontShift"], p["backShift"]
        if not all(isinstance(s, list) and len(s) == len(poses) for s in (a, b)):
            raise ValueError("need both shifts for every pose")
        shifts = []
        for pose, f, g in zip(poses, a, b):
            fx, fy = pair(f)
            gx, gy = pair(g)
            x, y = fx - gx, fy - gy
            slip = math.hypot(x, y)
            if not math.isfinite(slip):
                raise ValueError("relative shift overflow")
            if worst is None or slip > worst["slip"]:
                worst = dict(at=at, pose=pose, slip=slip, delta=[x,y])
            shifts.append((x, y))
            xmin, xmax = min(xmin, x), max(xmax, x)
            ymin, ymax = min(ymin, y), max(ymax, y)
        if relation == "overlap" or "intoCover" in p:
            u, v = pair(p["intoCover"])
            length = math.hypot(u, v)
            if not length or not math.isfinite(length):
                raise ValueError("invalid normal")
            u, v = u/length, v/length
            normal = [u*x + v*y for x,y in shifts]
            tangent = [-v*x + u*y for x,y in shifts]
            inward = max(0, max(normal))
            lo, hi = min(0, min(tangent)), max(0, max(tangent))
            bounds.append(dict(at=at, inward=inward, lateral=[lo, hi],
                               inwardPose=poses[normal.index(inward)] if inward else None,
                               lateralPoses=[poses[tangent.index(k)] if k else None for k in (lo, hi)]))
    result["riskSample"] = worst
    if relation in ("continuous", "attached") and "allowance" in contact:
        limit = contact["allowance"]
        if not number(limit) or limit < 0:
            raise ValueError("allowance must be finite and nonnegative")
        result.update(allowance=limit, overAllowance=worst["slip"] > limit)
    if relation == "overlap":
        result["sampledXY"] = [math.floor(xmin), math.ceil(xmax), math.floor(ymin), math.ceil(ymax)]
    if bounds:
        result["bounds"] = bounds
    return result


def evaluate(data):
    poses = labels(data["poses"])
    contacts = data["contacts"]
    if not isinstance(contacts, list) or not contacts:
        raise ValueError("no contacts")
    labels([c["id"] for c in contacts])
    records = {}
    for c in contacts:
        try:
            records[c["id"]] = review(c, poses)
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise ValueError(f"{c['id']}: {exc}") from exc
    return dict(poses=poses, contacts=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sketch", type=Path)
    args = parser.parse_args()
    try:
        report = evaluate(json.loads(args.sketch.read_bytes()))
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, TypeError, KeyError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
