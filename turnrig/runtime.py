"""Inventory only the files a generated model descriptor actually declares."""
from pathlib import Path

from .bundle import digest, local_file
from .model import read_json, require


def inventory(model):
    path = Path(model).resolve(strict=True)
    doc = read_json(path)
    refs = doc["FileReferences"]
    require(doc["Version"] == 3 and refs.get("Textures"), "expected a textured version 3 model")
    names = [path.name, refs["Moc"], *refs["Textures"]]
    names += [refs[key] for key in ("Physics", "DisplayInfo", "Pose", "UserData") if refs.get(key)]
    for rows in [refs.get("Expressions", []), *refs.get("Motions", {}).values()]:
        for row in rows:
            names.append(row["File"])
            if row.get("Sound"):
                names.append(row["Sound"])
    require(len(set(names)) == len({n.casefold() for n in names}), "case-aliased runtime paths")
    return {name: digest(local_file(path.parent, name)) for name in sorted(set(names))}
