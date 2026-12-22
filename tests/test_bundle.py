from copy import deepcopy
import os
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from turnrig.bundle import digest, freeze, local_file, verify
from turnrig.compiler import pin_atlas
from turnrig.model import Plan, read_json, write_json
from turnrig.rebuild import _bleed, rebuild, verify_build

try:
    from PIL import Image
except ImportError:
    Image = None


def make_marker(source):
    """An unpinned, unprofiled two-layer marker, independent of any character."""
    source.mkdir()
    layout = dict(format="psd2live-layout", version=1, name="Marker",
                  canvas=dict(width=512, height=512), layers=[])
    for key, x, y, w, h, color in (("Track", 72, 226, 368, 60, "#246d83"),
                                  ("Pointer", 212, 184, 88, 144, "#eb7745")):
        Image.new("RGBA", (w,h), color).save(source/(key + ".png"))
        layout["layers"].append(dict(id=key, name=key, tags=["objects"],
            image=dict(path=key + ".png", width=w, height=h),
            rect=dict(left=x, top=y, width=w, height=h)))
    rig = Plan("Marker")
    rig.param("ParamAngleX", -30, 30)
    rig.warp("Slide", ["Pointer"], [196, 168, 120, 176], (2,2), {"ParamAngleX":[-30,0,30]},
             lambda x,y,ParamAngleX: (x + 3*ParamAngleX, y))
    rig.spec["settings"] = dict(atlasSize=1024)
    write_json(source/"layout.json", layout)
    write_json(source/"poses.json", rig.spec)


@unittest.skipUnless(Image, "input bundles require Pillow")
class BundleTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.src = self.root/"data"
        self.bundle = self.root/"input"
        make_marker(self.src)

    def freeze(self, **options):
        return freeze(self.src/"layout.json", self.src/"poses.json", self.bundle, **options)

    def test_move_and_rebuild_without_original_paths(self):
        (self.src/"unrelated.moc3").write_bytes(b"never copied")
        summary = self.freeze()
        self.assertEqual(summary["files"], 5)
        self.assertEqual(summary["keyforms"], 3)
        self.src.rename(self.root/"away")
        moved = self.root/"different"/"输入"
        copytree(self.bundle, moved)
        self.assertEqual(verify(moved)["summary"], summary)
        self.assertFalse(any(moved.rglob("*.moc3")))
        with self.assertRaises(ValueError):
            rebuild(moved, moved/"build", "not-used")
        with self.assertRaises(ValueError):
            rebuild(moved, self.bundle, "not-used")

    def test_only_declared_extras(self):
        profile = self.src/"sample.vtube.json"
        settings = dict(Version=1, FileReferences=dict(Model="Marker.model3.json", Icon="face.png",
                        IdleAnimation="loop.motion3.json"), ParameterSettings=[],
                        Hotkeys=[dict(Action="TriggerAnimation", File="loop.motion3.json")])
        write_json(profile, settings)
        (self.src/"face.png").write_bytes((self.src/"Track.png").read_bytes())
        write_json(self.src/"loop.motion3.json", {"Version":3, "Curves":[dict(Target="Parameter", Id="ParamAngleX")]})
        model = self.src/"Marker.model3.json"
        write_json(model, {"FileReferences":{"Moc":"not-in-input.moc3",
                    "Motions":{"Idle":[{"File":"loop.motion3.json"}]}}})
        with self.assertRaisesRegex(ValueError, "unlisted VTS"):
            self.freeze(profile=profile)
        self.freeze(profile=profile, motions=model)
        plan = verify(self.bundle)
        self.assertEqual({k for k in plan["hashes"] if k.startswith("extras/")},
                         {"extras/Marker.vtube.json","extras/face.png","extras/loop.motion3.json"})
        self.assertFalse(any(self.bundle.rglob("*.model3.json")))

    def test_invalid_profile_and_curve(self):
        profile = self.src/"profile.json"
        cfg = dict(Version=1, FileReferences=dict(Model="Wrong.model3.json"),
                   ParameterSettings=[dict(OutputLive2D="Unknown")], Hotkeys=[])
        write_json(profile, cfg)
        with self.assertRaisesRegex(ValueError, "different model"):
            self.freeze(profile=profile)
        cfg["FileReferences"]["Model"] = "Marker.model3.json"
        write_json(profile, cfg)
        with self.assertRaisesRegex(ValueError, "unknown VTS"):
            self.freeze(profile=profile)
        index = self.src/"motions.json"
        write_json(index, dict(Idle=[dict(File="idle.motion3.json")]))
        write_json(self.src/"idle.motion3.json", dict(Version=3, Curves=[dict(Target="Parameter",Id="X")]))
        with self.assertRaisesRegex(ValueError, "unknown parameter"):
            self.freeze(motions=index)
        self.assertFalse(self.bundle.exists())

    def test_reject_changes_before_editor(self):
        self.freeze()
        for rel in ("poses.json", "layers/layout.json", "layers/Pointer.png", "recipe.json"):
            path = self.bundle/rel
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.subTest(rel=rel), patch("turnrig.rebuild.compile_project") as editor:
                with self.assertRaisesRegex(ValueError, "hash mismatch"):
                    rebuild(self.bundle, self.root/"out", "not-used")
                editor.assert_not_called()
            path.write_bytes(original)
        extra = self.bundle/"extra.txt"
        extra.write_text("unlisted")
        with self.assertRaisesRegex(ValueError, "unexpected/missing"):
            verify(self.bundle)
        extra.unlink()
        (self.bundle/"layers/Track.png").unlink()
        with self.assertRaisesRegex(ValueError, "unexpected/missing"):
            verify(self.bundle)

    def test_invalid_dimensions_id_and_path(self):
        path = self.src/"layout.json"
        layout = read_json(path)
        for change in ("width", "id", "path", "mismatch"):
            data = deepcopy(layout)
            layer = data["layers"][0]
            if change == "width":
                layer["rect"]["width"] += 1
            if change == "id":
                layer["id"] = "Pointer"
            if change == "path":
                layer["image"]["path"] = "../data/Track.png"
            if change == "mismatch":
                layer["image"]["path"] = "Pointer.png"
            write_json(path, data)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.freeze()
        for name in ("../data", "/etc/passwd", "C:/private", "a\\b", "bad//file", "file:stream",
                     "CON", "aux.txt", "a./b", "foo /bar", "./Track.png"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                local_file(self.src, name)

    def test_bad_pins(self):
        placement = self.src/"placement.json"
        a = dict(x=40,y=20,page=0)
        for b in (None, a, dict(x=970,y=20,page=0), dict(x=300,y=85,page=0), dict(x=500,y=30,page=-1)):
            pins = {"Track":a}
            if b:
                pins["Pointer"] = b
            write_json(placement, dict(tiles=pins))
            with self.subTest(b=b), self.assertRaisesRegex(ValueError, "atlas"):
                self.freeze(placement=placement)
        pins["Pointer"] = dict(x=480,y=20,page=0)
        write_json(placement, dict(tiles=pins, drift=[["Track"]]))
        self.freeze(placement=placement)
        self.assertEqual(verify(self.bundle)["recipe"]["tiles"], pins)

    @unittest.skipUnless(os.environ.get("ANIMARE_TEST_BLEED"), "optional Node + pngjs test")
    def test_bleed_preserves_visible_pixels_and_radius(self):
        path = self.root/"tex.png"
        page = Image.new("RGBA", (21,3))
        page.putpixel((8,1), (31,75,200,120))
        page.putpixel((10,1), (120,22,18,0))
        page.save(path)
        _bleed([path])
        with Image.open(path) as actual:
            self.assertEqual(actual.getpixel((8,1)), (31,75,200,120))
            self.assertEqual(actual.getpixel((10,1)), (120,22,18,0))
            self.assertEqual(actual.getpixel((2,1)), (31,75,200,0))
            self.assertEqual(actual.getpixel((1,1)), (0,0,0,0))

    @unittest.skipUnless(os.environ.get("ANIMARE_TEST_EDITOR"), "requires local PSD2Live")
    def test_native_marker(self):
        self.freeze()
        self.src.rename(self.root/"away")
        out = self.root/"out"
        report = rebuild(self.bundle, out, os.environ["ANIMARE_TEST_EDITOR"], cmo3=True)
        self.assertTrue(verify_build(self.bundle, out, editor=os.environ["ANIMARE_TEST_EDITOR"])["reexported"])
        self.assertEqual(report["supplied"], [])
        self.assertEqual(report["cubism"], digest(out/"Marker.cmo3"))
        folder = out/"runtime/Marker"
        self.assertEqual(report["files"], {f.relative_to(folder).as_posix():digest(f)
                                           for f in folder.rglob("*") if f.is_file()})
        (folder/"Marker.moc3").write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "runtime hash mismatch"):
            verify_build(self.bundle, out)


class PinTests(unittest.TestCase):
    def test_readback_detects_repacking(self):
        editor = Mock()
        editor.edit.return_value = {}
        tiles = {"Part":dict(x=8,y=9,page=0)}
        wrong = {"tiles":[dict(layer_id="Part", x=60, y=9, page=0)]}
        right = {"tiles":[dict(layer_id="Part", **tiles["Part"])]}
        editor.query.side_effect = [wrong, right]
        self.assertEqual(pin_atlas(editor,tiles), [["Part"],[]])
        editor.query.side_effect = [wrong]*3
        with self.assertRaisesRegex(ValueError, "did not converge"):
            pin_atlas(editor,tiles)
