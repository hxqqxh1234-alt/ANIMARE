"""Recompile sealed layer/pose inputs and assemble the runtime from declared assets."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory

from .bundle import digest, local_file, verify
from .compiler import compile_project, export
from .model import read_json, require, write_json
from .runtime import inventory


def _bleed(textures=()):
    script = Path(__file__).with_name("bleed.cjs")
    run = subprocess.run(["node", str(script.resolve()), *map(str, textures)], check=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="utf-8",
                         timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return json.loads(run.stdout)


def _assemble(root, raw, plan, report):
    spec, recipe = plan["spec"], plan["recipe"]
    name = spec["name"]
    model, profile = raw/(name + ".model3.json"), raw/(name + ".vtube.json")
    cfg = read_json(model)
    refs = cfg["FileReferences"]
    generated = inventory(model)
    require(set(report["files"]) == set(generated) | {profile.name}, "unexpected exporter inventory")
    require(not spec["physics"] or refs.get("Physics"), "missing exported physics")
    require([e["name"] for e in spec["expressions"]] == [e["Name"] for e in refs.get("Expressions", [])],
            "expression set changed during export")
    if recipe["motions"]:
        require(not refs.get("Motions"), "both editor and input supply motions")
        refs["Motions"] = recipe["motions"]
        write_json(model, cfg, pretty=True)
    if recipe["bleed"]:
        pages = [local_file(raw, f) for f in refs["Textures"]]
        require(len(pages) == len(set(pages)) > 0, "missing or duplicate textures")
        bleed = _bleed(pages)
        for page, rel, stats in zip(pages, refs["Textures"], bleed["pages"], strict=True):
            stats.update(file=rel, before=generated[rel], after=digest(page))
    else:
        bleed = None

    supplied = []
    for key, expected in plan["hashes"].items():
        if not key.startswith("extras/"):
            continue
        rel = key.removeprefix("extras/")
        dst = raw/rel
        require(dst == profile or not dst.exists(), "asset conflicts with export: " + rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        copyfile(local_file(root, key), dst)
        require(digest(dst) == expected, "asset changed: " + rel)
        supplied.append(rel)
    files = inventory(model)
    settings = read_json(profile)
    require(settings["FileReferences"]["Model"] == model.name, "wrong VTS model reference")
    files[profile.name] = digest(profile)
    if icon := settings["FileReferences"].get("Icon"):
        files[icon] = digest(local_file(raw, icon))
    require(set(files) == set(generated) | {profile.name} | set(supplied), "unexpected packaged files")
    return dict(files=files, supplied=supplied, bleed=bleed)


def _check_files(folder, expected):
    names = {f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()}
    require(names == set(expected), f"missing/unlisted files: {sorted(names ^ set(expected))}")
    for rel, signature in expected.items():
        require(digest(local_file(folder, rel)) == signature, "runtime hash mismatch: " + rel)


def verify_build(root, out, *, editor=None):
    """Check the saved files. Reopen and export the project only when explicitly requested."""
    root, out = Path(root).resolve(strict=True), Path(out).resolve(strict=True)
    plan = verify(root)
    receipt = read_json(local_file(out, "receipt.json"))
    require(receipt["input"] == plan["summary"], "build belongs to different inputs")
    name = plan["spec"]["name"]
    project = local_file(out, name + ".psd2live")
    authoring = local_file(out, "authoring.json")
    require(digest(authoring) == receipt["authoring"], "editor readback changed")
    validation = read_json(authoring)["validation"]
    require(receipt["project"] == digest(project) == validation["source_sha256"], "project changed")
    for fmt in ("vtube-studio", "cmo3") if "cubism" in receipt else ("vtube-studio",):
        require(read_json(local_file(out, f"{name}.{fmt}.report.json")) == receipt["reports"][fmt],
                "export report changed: " + fmt)
    if "cubism" in receipt:
        require(digest(local_file(out, name + ".cmo3")) == receipt["cubism"], "cmo3 changed")
    _check_files(out/"runtime"/name, receipt["files"])
    if editor:
        with TemporaryDirectory(prefix="reexport-") as tmp:
            raw = Path(tmp)/name
            fresh = read_json(export(editor, project, raw, "vtube-studio"))
            require(fresh == receipt["reports"]["vtube-studio"], "export report differs after reopening")
            files = _assemble(root, raw, plan, fresh)["files"]
            require(files == receipt["files"], "runtime differs after reopening")
    return dict(input=plan["summary"]["sha256"], runtimeFiles=len(receipt["files"]),
                receipt=digest(out/"receipt.json"), reexported=bool(editor))


def rebuild(root, out, editor, *, cmo3=False):
    """An output is complete only when the receipt has been written."""
    root, out = Path(root).resolve(strict=True), Path(out).resolve()
    require(not out.is_relative_to(root), "output must be outside the input folder")
    require(not out.exists(), "use a new output directory")
    plan = verify(root)
    if plan["recipe"]["bleed"]:
        _bleed()  # Fail before launching the editor if the optional Node dependency is missing.
    project = compile_project(editor, root/"layers/layout.json", root/"poses.json", out,
                              tiles=plan["recipe"]["tiles"])
    entry = read_json(out/"authoring.json")["validation"]
    require(entry["source_sha256"] == digest(project), "saved project changed")
    receipt = dict(input=plan["summary"], python=platform.python_version(), editor=digest(editor),
                   project=digest(project), authoring=digest(out/"authoring.json"), reports={})
    for fmt in (["vtube-studio", "cmo3"] if cmo3 else ["vtube-studio"]):
        with TemporaryDirectory(dir=out, prefix="export-") as tmp:
            raw = Path(tmp)/project.stem
            report_path = export(editor, project, raw, fmt)
            report = read_json(report_path)
            receipt["reports"][fmt] = report
            require(all(item["feature"] != "parameter_grid" for item in report["losses"]),
                    "export changed the parameter grid")
            report_path.rename(out/report_path.name)
            if fmt == "vtube-studio":
                receipt.update(_assemble(root, raw, plan, report))
                _check_files(raw, receipt["files"])
                (out/"runtime").mkdir()
                raw.rename(out/"runtime"/project.stem)
            else:
                name = project.stem + ".cmo3"
                local_file(raw, name).rename(out/name)
                receipt["cubism"] = digest(out/name)
    require(verify(root)["summary"] == plan["summary"], "inputs changed during build")
    write_json(out/"receipt.json", receipt, pretty=True)
    return receipt
