"""Validate a drawing, freeze named inputs, then build or verify an editable project."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from .bundle import _layers, freeze, verify
from .model import read_json, require
from .rebuild import rebuild, verify_build


def main():
    cli = argparse.ArgumentParser(prog="python -m turnrig", description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    check = sub.add_parser("check", help="check a layout and design without starting an editor")
    pack = sub.add_parser("freeze", help="make a new, self-contained input directory")
    for p in (check, pack):
        p.add_argument("layout", type=Path)
        p.add_argument("poses", type=Path)
    pack.add_argument("destination", type=Path)
    for flag in ("motions", "profile", "placement"):
        pack.add_argument("--" + flag, type=Path)
    pack.add_argument("--bleed", action="store_true")
    build = sub.add_parser("rebuild", help="compile and export to a new directory")
    test = sub.add_parser("verify", help="verify the input and optionally the corresponding build")
    for p in (build, test):
        p.add_argument("source", type=Path)
        p.add_argument("--editor", type=Path, help="explicit PSD2Live executable, re-export when verifying")
    build.add_argument("out", type=Path)
    build.add_argument("--cmo3", action="store_true")
    test.add_argument("--built", type=Path)
    args = cli.parse_args()
    if args.action == "check":
        return _layers(args.layout.resolve(strict=True), read_json(args.poses), None)[1]
    if args.action == "freeze":
        return freeze(args.layout, args.poses, args.destination, motions=args.motions,
                      profile=args.profile, placement=args.placement, bleed=args.bleed)
    if args.action == "rebuild":
        editor = args.editor or os.getenv("PSD2LIVE_EXE")
        require(editor, "pass --editor or set PSD2LIVE_EXE")
        return rebuild(args.source, args.out, editor, cmo3=args.cmo3)
    if args.built:
        return verify_build(args.source, args.built, editor=args.editor)
    require(not args.editor, "--editor also needs --built for verification")
    return verify(args.source)["summary"]


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, allow_nan=False, indent=2))
    except (ValueError, KeyError, IndexError, TypeError, OSError, RuntimeError,
            ImportError, subprocess.SubprocessError) as exc:
        sys.exit(f"ANIMARE: {exc}")
