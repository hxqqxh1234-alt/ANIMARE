"""Small failures caught while moving authoring out of a single workstation."""
import copy
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

from PIL import Image

import beacon
from turnrig.bundle import verify
from turnrig.compiler import _offsets, _structure
from turnrig.editor import Workspace
from turnrig.model import Plan, read_json, validate, write_json
from turnrig.motion import motion

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT/".agents/skills/animare/scripts/flow.py"
REPLAY = FLOW.with_name("replay.py")


class Design(unittest.TestCase):
    def setUp(self):
        self.rig = Plan("Test", 2)
        self.rig.param("Left", -1, 1)
        self.rig.param("Raise", -1, 1)
        self.rig.warp("Parent", ["A", "B"], (4, 2, 100, 50), (2, 2),
                      {"Left": [-1, 0, 1]}, lambda x, y, Left: (x+10*Left, y))
        self.rig.warp("Child", ["B"], (24, 12, 25, 20), (3, 2),
                      {"Left": [-1, 0, 1], "Raise": [-1, 0, 1]},
                      lambda x, y, Left, Raise: (x+5*Left, y-2*Raise))
        self.layout = dict(format="psd2live-layout", version=1, layers=[{"name": n} for n in "AB"])

    def test_spaces_and_default(self):
        self.assertEqual(validate(self.rig.spec, self.layout)["keyforms"], 12)
        edits = _structure(self.rig.spec, set(), {"A": "m1", "B": "m2"})
        outer, inner = [k["bounds"] for tag, k in edits if tag == "canvas_warp"]
        self.assertEqual(outer, dict(x=8, y=4, w=200, h=100))
        self.assertEqual(inner, dict(x=.2, y=.2, w=.25, h=.4))
        changes = list(_offsets(self.rig.spec["controls"][1]))
        self.assertEqual(len(changes), 8)
        self.assertEqual(changes[-1]["operations"][0]["delta"], (.2, -.1))
        self.assertEqual(changes[-1]["operations"][0]["selection"]["indices"], list(range(12)))

    def test_seventeenth_operation_observes_the_new_width(self):
        rig = Plan("Shift")
        rig.param("A", -1, 1)
        rig.warp("Cage", ["B"], (0, 0, 100, 10), (16, 1), {"A": [0, 1]},
                 lambda x, y, A: (x + A*(-10 if x == 0 else x/10), y))
        a, b = list(_offsets(rig.spec["controls"][0]))
        self.assertEqual(len(a["operations"]), 16)
        self.assertEqual(a["operations"][0]["selection"]["indices"], [0, 17])
        self.assertAlmostEqual(b["operations"][0]["delta"][0], 10 / (103.125+10))

    def test_bad_keys_and_fold(self):
        for reason in ("missing", "duplicate", "flipped", "nonfinite"):
            bad = copy.deepcopy(self.rig.spec)
            forms = bad["controls"][1]["forms"]
            if reason == "missing":
                forms.pop(1)
            elif reason == "duplicate":
                forms.append(forms[-1])
            elif reason == "flipped":
                forms[1]["offsets"][0] = [200, 200]
            else:
                forms[-1]["offsets"][1][1] = math.nan
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                validate(bad, self.layout)

    def test_mixed_parents_and_named_masks(self):
        self.rig.spec["clips"] = {"B": "A", "A": "B"}
        with self.assertRaisesRegex(ValueError, "cyclic"):
            validate(self.rig.spec, self.layout)
        self.rig.spec["clips"].clear()
        self.rig.rotate("Invalid", ["A", "B"], (0, 0), "Left", [(-1, -4), (0, 0), (1, 4)])
        with self.assertRaisesRegex(ValueError, "mixed parents"):
            validate(self.rig.spec, self.layout)

    def test_motion_preserves_decimals_strings_and_counts(self):
        data = motion([{"Left": v} for v in (0, 1e-8, 0)], 30, self.rig.spec["parameters"])
        data["note"] = 'Literal "1e-8"'
        self.assertEqual(data["Meta"]["TotalPointCount"], 3)
        self.assertEqual(data["Meta"]["TotalSegmentCount"], 2)
        self.assertAlmostEqual(data["Meta"]["Duration"], 2 / 30)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"Move.motion3.json"
            write_json(path, data)
            self.assertEqual(read_json(path), data)
            text = path.read_text(encoding="utf-8")
            self.assertIn("0.00000001", text)
            self.assertGreater(len(text.splitlines()), 10)
        for channel in ({"Left": 1.1}, {"Left": math.nan}, {"Raise": 0}):
            with self.assertRaises(ValueError):
                motion([{"Left": 0}, channel], 30, self.rig.spec["parameters"])

    def test_editor_batch_limits_and_order(self):
        workspace = Workspace(None)
        seen = []
        def capture(_, edits, summary):
            seen.extend(item["request"]["n"] for item in edits)
            return {"edit_count": len(edits)}
        workspace.edit = Mock(side_effect=capture)
        workspace.apply("Order", (("op", {"n": n}) for n in range(193)))
        self.assertEqual(seen, list(range(193)))
        self.assertEqual(workspace.edit.call_count, 3)


class PublicEntry(unittest.TestCase):
    def command(self, *args, fail=False):
        done = subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=ROOT,
                              capture_output=True, encoding="utf-8", timeout=330)
        if fail:
            self.assertNotEqual(done.returncode, 0)
        else:
            self.assertEqual(done.returncode, 0, done.stderr[-1200:])
        return done.stdout

    def test_intake_and_branch_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            image, case = Path(tmp)/"sample.png", Path(tmp)/"case"
            Image.new("RGBA", (17, 23), "#149865").save(image)
            self.command(FLOW, "intake", case, image)
            self.assertEqual((case/"F00.png").read_bytes(), image.read_bytes())
            self.command(FLOW, "intake", case, image, fail=True)
            (case/"F00.png").write_bytes(b"changed")
            self.command(FLOW, "check", case, fail=True)
            beacon.make(Path(tmp)/"fixture")
            (Path(tmp)/"fixture/v01").rename(case/"v01")
            for message in ("Source changed", "without source.json"):
                check = subprocess.run([sys.executable, "-B", REPLAY, case, case/"video", "Test",
                                        "--version", "v01"], capture_output=True)
                self.assertNotEqual(check.returncode, 0)
                self.assertIn(message.encode(), check.stderr)
                if (case/"source.json").exists():
                    (case/"source.json").unlink()
            self.assertFalse((case/"selection.json").exists())
            self.assertFalse((case/"video").exists())

    def test_fixture_can_move_and_be_checked_in_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)/"experiment"
            self.assertEqual(beacon.make(case)["keyforms"], 6)
            bundle = case/"v01/input"
            moved = bundle.rename(Path(tmp)/"independent")
            summary = json.loads(self.command("-m", "turnrig", "verify", moved))
            self.assertEqual(summary, verify(moved)["summary"])
            self.assertEqual(summary["masks"], 1)
            self.assertEqual(summary["files"], 8)

    @unittest.skipUnless(os.getenv("ANIMARE_TEST_EDITOR") and os.getenv("ANIMARE_RENDERER"),
                         "requires a local editor and offscreen renderer")
    def test_beacon_pixels_selection_and_replay(self):
        import shutil
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)/"instrument"
            beacon.make(case)
            self.command(FLOW, "build", case, "v01", "--editor", os.environ["ANIMARE_TEST_EDITOR"])
            self.command(FLOW, "select", case, "v01")
            shutil.copytree(case/"v01", case/"copy")
            self.command(FLOW, "select", case, "copy")
            self.assertEqual(json.loads(self.command(FLOW, "undo", case))["version"], "v01")
            self.assertEqual(json.loads(self.command(FLOW, "redo", case))["version"], "copy")
            original = (case/"selection.json").read_bytes()
            (case/"v01/build/receipt.json").write_text("{}", encoding="utf-8")
            self.command(FLOW, "undo", case, fail=True)
            self.assertEqual((case/"selection.json").read_bytes(), original)
            dest = case/"stills"
            self.command(FLOW, "render", case, dest, "--poses", case/"stills.json", "--size", "512")
            self.assertTrue(read_json(dest/"frames.json")["returned"])
            pos = {}
            for pose in ("left", "center", "right", "both"):
                with Image.open(dest/(pose+".png")) as f:
                    rgba = np.asarray(f)
                y, x = np.where((rgba[..., 0] > 220) & (rgba[..., 1] < 190)
                                & (rgba[..., 2] < 125) & (rgba[..., 3] > 160))
                self.assertGreater(len(x), 5000)
                pos[pose] = (x.mean(), y.mean())
            self.assertAlmostEqual(pos["right"][0]-pos["left"][0], 224, delta=3)
            self.assertAlmostEqual(pos["both"][1]-pos["right"][1], -36, delta=3)
            self.assertAlmostEqual(pos["both"][0]-pos["right"][0], 0, delta=1)
            if shutil.which("ffmpeg"):
                self.command(REPLAY, case, case/"clip", "Test", "--size", "512")
                data = read_json(case/"clip/playback.json")
                self.assertEqual(data["decoded"], 120)
                lo, hi = data["spans"]["ParamSlide"]
                self.assertLess(lo, -.95)
                self.assertGreater(hi, .95)
