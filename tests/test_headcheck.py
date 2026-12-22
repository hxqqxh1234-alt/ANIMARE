"""Synthetic layered marker. The rectangles measure geometry, not anatomy or style."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from turnrig.bundle import freeze
from turnrig.headcheck import audit, main, outline
from turnrig.model import Plan, validate, write_json
from turnrig.rebuild import rebuild


ROLES = dict(face="Disk", neck="Post", ears=("West", "East"), locks=("TabA", "TabB"),
             yaw="Pan", pitch="Tilt")
OPTIONS = "--face Disk --neck Post --ears West East --locks TabA TabB --yaw Pan --pitch Tilt".split()


def marker(folder, *, scale=1., move=0, reverse=False, global_motion=0., fixed=False,
           defect=None, stroke=1., padding=0):
    folder.mkdir(parents=True)
    layout = dict(format="psd2live-layout", version=1, name="Sweep", canvas=dict(width=512, height=512), layers=[])
    rects = {"Post": (225, 250, 84, 110), "West": (120, 180, 60, 65), "East": (338, 182, 67, 72),
             "Disk": (160, 90, 203, 230), "TabA": (118, 125, 49, 146), "TabB": (357, 115, 44, 165)}
    for index, (name, (x, y, w, h)) in enumerate(rects.items()):
        size = (w + 2*padding, h + 2*padding)
        fill = (30 + 25*index, 165, 102, 255)
        image = Image.new("RGBA", size)
        image.paste(fill, (padding, padding, padding + w, padding + h))
        image.save(folder/(name + ".png"))
        layout["layers"].append(dict(id=name, name=name, tags=["marker"],
            image=dict(path=name + ".png", width=size[0], height=size[1]),
            rect=dict(left=x+move-padding, top=y+move-padding, width=size[0], height=size[1])))
    rig = Plan("Sweep", scale)
    rig.spec["settings"] = dict(atlasSize=1024)
    rig.param("Pan", -35, 30, 5)
    rig.param("Tilt", -1, 2)
    pan = [-35, 5, 30]
    axes = {"Pan": pan, "Tilt": [-1, 0, 2]}
    def warp(name, members, domain, rule):
        def delta(x, y, Pan=5, Tilt=0):
            a = (Pan - 5) / (40 if Pan < 5 else 25) * (-1 if reverse else 1)
            b = Tilt / (1 if Tilt < 0 else 2)
            dx, dy = rule(a, b, y*scale - move)
            return x + dx/scale, y + dy/scale
        rig.warp(name, members, [-100/scale, -100/scale, 740/scale, 740/scale], (3, 3), domain, delta)
    if global_motion:
        warp("Track", list(rects), axes, lambda a, b, y: (global_motion*a, global_motion*b))
    warp("Group", list(rects)[1:], axes, lambda a, b, y: (34*a, 15*b))
    warp("Pivot", ["Post"], axes, lambda a, b, y: ((360-y)*.06*stroke*a, 0 if fixed else (360-y)*.09*b))
    if defect == "narrow":
        # Sole authored defect, between regular yaw and pitch samples.
        warp("Cut", ["West"], {"Pan": [5, 14, 14.1, 14.2, 30], "Tilt": [0, 1.12, 1.14, 1.16, 2]},
             lambda a, b, y: (-29 if .36 < a < .368 and .565 < b < .575 else 0, 0))
    elif defect == "slip":
        warp("Slide", ["TabB"], {"Pan": pan}, lambda a, b, y: (100*a, 0))
    elif defect == "dim":
        rig.opacity(["West"], "Pan", [(-35, 0), (5, 0), (30, 0)])
    elif defect == "roll":
        rig.rotate("Wheel", ["West"], [150/scale, 205/scale], "Tilt", [(-1, -1), (0, 0), (2, 1)])
    validate(rig.spec, layout)
    write_json(folder/"layout.json", layout)
    write_json(folder/"design.json", rig.spec)
    return rig.spec, {l["name"]: outline(l, folder, scale) for l in layout["layers"]}


class HeadCheckTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def run_case(self, **options):
        spec, paths = marker(self.root/"source", **options)
        return audit(spec, paths, positive="left" if options.get("reverse") else "right", **ROLES)

    def test_aliases_asymmetric_ranges_nonzero_default(self):
        result = self.run_case()
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["samples"], 187)
        self.assertEqual(len(result["response"]), 34)
        self.assertGreater(result["ears"]["West"]["minOverlap"], 18)

    def test_mirror_move_scale_padding_and_common_parent(self):
        trial = self.run_case(scale=2.5, move=40, padding=8, reverse=True, global_motion=42.)
        self.assertTrue(trial["ok"], trial["problems"])
        self.assertAlmostEqual(trial["upperTravelWidths"], .06*.75*109/84, places=5)

    def test_translation_does_not_animate_neck(self):
        result = self.run_case(fixed=True, global_motion=20.)
        self.assertEqual(result["problems"], ["neck/pitch-support"])

    def test_overtravel_uses_relative_motion(self):
        result = self.run_case(stroke=4., global_motion=25.)
        self.assertEqual(result["problems"], ["neck/yaw-travel"])

    def test_fused_torso_cannot_dilute_excessive_neck_travel(self):
        spec, paths = marker(self.root/"src", stroke=4.)
        original = audit(spec, paths, **ROLES)
        y = np.arange(360.5, 500., 1.)
        garment = np.column_stack((y, np.full_like(y, 14.), np.full_like(y, 498.)))
        paths["Post"] = np.vstack((paths["Post"], garment))
        fused = audit(spec, paths, **ROLES)
        self.assertEqual(fused["problems"], ["neck/yaw-travel"])
        self.assertEqual(original["neckBand"], fused["neckBand"])
        self.assertEqual(original["upperTravelWidths"], fused["upperTravelWidths"])

    def test_wrong_body_without_throat_is_unmeasurable(self):
        spec, paths = marker(self.root/"src")
        paths["Post"][:, 0] += 100
        with self.assertRaisesRegex(ValueError, "no supported neck"):
            audit(spec, paths, **ROLES)

    def test_angular_spike_on_one_side(self):
        result = self.run_case(defect="narrow")
        self.assertEqual(result["problems"], ["West/contact"])
        self.assertEqual(result["ears"]["West"]["gapSamples"], 1)
        np.testing.assert_allclose(result["ears"]["West"]["worstContact"], [14.1, 1.14])

    def test_one_lock(self):
        self.assertEqual(self.run_case(defect="slip")["problems"], ["East/lock-slip"])

    def test_unsupported_is_not_a_pass(self):
        with self.assertRaisesRegex(ValueError, "rotation"):
            self.run_case(defect="roll")

    def test_hidden_ear_is_not_a_pass(self):
        with self.assertRaisesRegex(ValueError, "opacity"):
            self.run_case(defect="dim")

    def test_wrong_mapping_and_missing_evidence(self):
        spec, paths = marker(self.root/"src")
        with self.assertRaisesRegex(ValueError, "ordered"):
            audit(spec, paths, **{**ROLES, "ears": ("East", "West")})
        del paths["Post"]
        with self.assertRaisesRegex(ValueError, "missing layer"):
            audit(spec, paths, **ROLES)
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main([str(self.root), str(self.root), *OPTIONS]), 2)
        self.assertFalse(json.loads(stream.getvalue())["ok"])

    @unittest.skipUnless(os.getenv("ANIMARE_TEST_EDITOR"), "optional local headless editor")
    def test_end_to_end_and_stale_build(self):
        source = self.root/"src"
        marker(source, scale=2., padding=3, global_motion=6)
        bundle, build = self.root/"input", self.root/"build"
        freeze(source/"layout.json", source/"design.json", bundle)
        rebuild(bundle, build, os.environ["ANIMARE_TEST_EDITOR"])
        args = [str(bundle), str(build), *OPTIONS]
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main(args), 0, stream.getvalue())
        self.assertTrue(json.loads(stream.getvalue())["ok"])
        # Only corrupt this test's disposable synthetic export.
        next((build/"runtime").rglob("*.moc3")).write_bytes(b"stale")
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main(args), 2)
        self.assertIn("runtime hash mismatch", json.loads(stream.getvalue())["invalid"])
