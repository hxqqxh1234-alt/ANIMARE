"""All fixtures are temporary. No model, runtime or client installation is needed."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from inspection.audit import scan
from inspection.demo import fixture, save


class InspectionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.model, self.editor, self.client = fixture(self.root)
        self.doc = self.load(self.model)
        self.refs = self.doc["FileReferences"]

    def load(self, file):
        return json.loads((self.root / file).read_bytes())

    def check_report(self, status, *codes, **kwargs):
        kwargs.setdefault("authoring", self.editor)
        result = scan(self.model, **kwargs)
        self.assertEqual(result["status"], status, result["issues"])
        self.assertTrue(set(codes) <= {x["code"] for x in result["issues"]}, result["issues"])
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        return result

    def test_read_only_and_direct_writes(self):
        def snapshot():
            return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.root.iterdir()}
        before = snapshot()
        r = self.check_report("declared", vts=self.client, required=["Swing"], require_mapped=["Tilt"])
        self.assertEqual(before, snapshot())
        self.assertEqual([m["index"] for m in r["motions"]], [0, 1])
        self.assertEqual([p["shared_ids"] for p in r["pairs"]], [["Pulse"], []])
        self.assertEqual(r["physics_status"], "declared")
        self.assertEqual(r["parameters"]["Tilt"]["physics_readers"], ["Follow"])
        self.assertEqual(r["parameters"]["Tilt"]["drivers"], ["mapping:0", "motions:1"])
        self.assertEqual(r["parameters"]["Swing"]["drivers"], ["physics:Follow"])
        self.assertNotIn("TestSignal", json.dumps(r))

    def test_missing_or_renamed_id(self):
        editor = self.load(self.editor)
        editor["parameters"][0]["id"] = "Pulse2"
        save(self.editor, editor)
        r = self.check_report("degraded", "not_in_editor", "not_in_display")
        self.assertIsNone(r["parameters"]["Pulse"]["range"])
        self.assertFalse(r["parameters"]["Pulse2"]["drivers"])
        self.assertEqual(r["pairs"][0]["shared_ids"], ["Pulse"])

    def test_required_id_unknown_to_every_file(self):
        r = self.check_report("degraded", "no_driver", "not_in_editor", "not_in_display", required=["Old"])
        self.assertFalse(r["parameters"]["Old"]["drivers"])

    def test_group_and_physics_reads_are_not_writers(self):
        self.doc["Groups"] = [dict(Target="Parameter", Name="Test", Ids=["Tilt"])]
        self.refs["Motions"]["Test"].pop()
        save(self.model, self.doc)
        r = self.check_report("degraded", "no_driver", required=["Tilt"])
        self.assertEqual(r["parameters"]["Tilt"]["groups"], ["Test"])
        self.assertEqual(r["parameters"]["Tilt"]["physics_readers"], ["Follow"])
        self.assertFalse(r["parameters"]["Tilt"]["drivers"])

    def test_physics_status_distinguishes_absent_and_broken(self):
        self.refs["Physics"] = "missing.json"
        save(self.model, self.doc)
        r = self.check_report("degraded", "physics", "no_driver", required=["Swing"])
        self.assertEqual(r["physics_status"], "unreadable")
        del self.refs["Physics"]
        save(self.model, self.doc)
        self.assertEqual(self.check_report("declared")["physics_status"], "absent")

    def test_empty_mapping_list_is_distinct_from_unknown(self):
        self.check_report("degraded", "not_mapped", vts=self.client, require_mapped=["Swing"])
        r = self.check_report("degraded", "mapping_unknown", require_mapped=["Tilt"])
        self.assertIsNone(r["mappings"])
        cfg = self.load(self.client)
        cfg["ParameterSettings"] = []
        save(self.client, cfg)
        r = self.check_report("degraded", "not_mapped", vts=self.client, require_mapped=["Tilt"])
        self.assertEqual(r["mappings"], [])
        cfg["FileReferences"]["Model"] = "other.model3.json"
        save(self.client, cfg)
        r = self.check_report("degraded", "vts", "mapping_unknown", vts=self.client, require_mapped=["Tilt"])
        self.assertIsNone(r["mappings"])

    def test_mapping_bounds_do_not_define_editor_limits(self):
        cfg = self.load(self.client)
        cfg["ParameterSettings"][0]["OutputRangeUpper"] = 2
        save(self.client, cfg)
        self.check_report("degraded", "outside_editor", vts=self.client)
        r = self.check_report("degraded", "no_authoring", authoring=None, vts=self.client)
        self.assertTrue(all(p["range"] is None for p in r["parameters"].values()))
        self.assertIsNone(r["parameters"]["Tilt"]["editor"])

    def test_damaged_editor_count_and_bounds(self):
        doc = self.load(self.editor)
        save(self.editor, doc | dict(validation=dict(parameters=4)))
        r = self.check_report("degraded", "editor_count")
        self.assertTrue(all(p["range"] is None for p in r["parameters"].values()))
        for bad in (False, None, "2", -1):
            with self.subTest(maximum=bad):
                doc["parameters"][0]["max"] = bad
                save(self.editor, doc)
                r = self.check_report("degraded", "bounds")
                self.assertIsNone(r["parameters"]["Pulse"]["range"])

    def test_bad_moc_paths_and_headers(self):
        for ref in ("missing.stub", "../outside", r"..\outside", "//host/share/file", "header.stub:stream",
                    "NUL", "pixel.png"):
            with self.subTest(ref=ref):
                self.refs["Moc"] = ref
                save(self.model, self.doc)
                self.check_report("blocked", "moc")

    def test_static_png_crc_truncation_and_missing_texture(self):
        png = self.root / "pixel.png"
        self.assertEqual(scan(png)["status"], "static_only")
        data = png.read_bytes()
        for broken in (data[:-2], data[:16] + bytes([data[16] ^ 1]) + data[17:]):
            png.write_bytes(broken)
            self.assertEqual(scan(png)["status"], "blocked")
            self.check_report("blocked", "texture")
        png.unlink()
        self.check_report("blocked", "texture")

    def test_bad_clips_never_count_as_disjoint(self):
        doc = self.load("Pulse.json")
        track = doc["Curves"][0]
        for patch in (dict(Target="Model"), dict(Segments=[0, 0, 1, 1, .4]),
                      dict(Segments=[0, 0, 0, 0, 1]), dict(Segments=[0, 0, 4, 1, 1])):
            with self.subTest(patch=patch):
                save(self.root / "Pulse.json", doc | {"Curves": [track | patch]})
                r = self.check_report("degraded", "clip")
                self.assertEqual([p["shared_ids"] for p in r["pairs"]], [None, []])
        self.refs["Expressions"][0]["File"] = "missing.json"
        save(self.model, self.doc)
        self.assertTrue(all(p["shared_ids"] is None for p in self.check_report("degraded", "clip")["pairs"]))

    def test_bezier_reports_only_endpoints(self):
        doc = self.load("Pulse.json")
        doc["Curves"][0]["Segments"] = [0, 0, 1, .3, 8, .7, -8, 1, .5]
        doc["Meta"]["TotalPointCount"] = 4
        save(self.root / "Pulse.json", doc)
        r = self.check_report("declared")
        self.assertEqual(r["motions"][0]["writes"]["Pulse"], dict(endpoint_min=0, endpoint_max=.5, first_max_s=1))

    def test_overwrite_and_add_have_different_meanings(self):
        doc = self.load("bias.json")
        doc["Parameters"][0]["Value"] = 2
        save(self.root / "bias.json", doc)
        self.check_report("degraded", "outside_editor")
        doc["Parameters"][0]["Blend"] = "Add"
        save(self.root / "bias.json", doc)
        self.check_report("declared")

    def test_invalid_and_duplicate_expression(self):
        self.refs["Expressions"] *= 2
        save(self.model, self.doc)
        self.check_report("degraded", "duplicate_expression")
        doc = self.load("bias.json")
        del doc["Parameters"][0]["Blend"]
        save(self.root / "bias.json", doc)
        self.assertIsNone(self.check_report("degraded", "clip")["pairs"][0]["shared_ids"])

    def test_missing_actions(self):
        del self.refs["Motions"], self.refs["Expressions"]
        save(self.model, self.doc)
        self.assertFalse(self.check_report("degraded", "no_motions", "no_expressions")["pairs"])

    def test_bad_json(self):
        for data in (b"{}", b"[]", b'{"Version":3,"Version":3}', b"{", b'{"x":NaN}', b'{"x":1e600}', b"\xff"):
            self.model.write_bytes(data)
            self.check_report("blocked", "model")

    def test_cli_exit_codes_and_json(self):
        args = [self.model, "--authoring", self.editor, "--vts", self.client]
        for params, code in (([*args, "--require", "Swing"], 0), ([*args, "--require-mapped", "Swing"], 1),
                             ([self.model], 1), ([self.root / "pixel.png"], 1), ([self.root / "missing.json"], 2)):
            proc = subprocess.run([sys.executable, "-B", "-S", "-m", "inspection.audit", *params],
                                  cwd=Path(__file__).resolve().parents[1], capture_output=True, encoding="utf-8")
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["schema"], "animare.inspection/1")


if __name__ == "__main__":
    unittest.main()
