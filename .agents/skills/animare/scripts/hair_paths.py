"""Read the ordered control definitions for explicitly identified hair layers."""
import argparse
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load(path):
    spec = read(path)
    if spec["schema"] != 1:
        raise ValueError(f"unsupported poses schema in {path}")
    layout = read(path.parent / "layers" / "layout.json")
    names = {item["name"] for item in layout["layers"]}
    return spec, names


def chain(inputs, layer):
    spec, names = inputs
    if layer not in names:
        raise ValueError(f"{layer!r} absent from layout, check the layer name")
    controls = []
    axes = set()
    for item in spec["controls"]:
        if layer in item["layers"]:
            # A sibling joining the cage does not itself move this layer.
            controls.append({k: v for k, v in item.items() if k != "layers"})
            for form in item["forms"]:
                axes.update(form["key"])
    params = {k: [spec["parameters"][k][a] for a in ("min", "default", "max")]
              for k in sorted(axes)}
    return spec["scale"], controls, params


def summary(controls):
    for item in controls:
        keys = sorted({k for form in item["forms"] for k in form["key"]})
        yield {"control": item["id"], "kind": item["kind"], "axes": keys,
               "forms": len(item["forms"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("poses", type=Path, help="frozen input/poses.json")
    parser.add_argument("--base", type=Path, help="previous input/poses.json for the same art")
    for name in ("front", "side", "rear"):
        parser.add_argument("--" + name, nargs="+", required=name != "side", default=[])
    args = parser.parse_args()
    try:
        current = load(args.poses)
        base = load(args.base) if args.base else None
        rows = {}
        for role in ("front", "side", "rear"):
            for name in getattr(args, role):
                if name in rows:
                    raise ValueError(f"{name!r} listed more than once")
                now = chain(current, name)
                row = {"role": role, "chain": list(summary(now[1]))}
                if base:
                    old = chain(base, name)
                    row["definition_changed"] = old != now
                    row["base_chain"] = list(summary(old[1]))
                rows[name] = row
        print(json.dumps({"scope": "control definitions only, no runtime or seam checks",
                          "layers": rows}, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
