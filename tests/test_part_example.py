import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.part_example import make
from turnrig.model import read_json, write_json


class PartExampleTest(unittest.TestCase):
    def test_both_entry_points_and_merged_negative_control(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)/"try"
            result = make(folder)
            self.assertEqual(result["maxJoinedError"], 0)
            self.assertLessEqual(result["maxHiddenError"], 1)

            def cli(module, *args):
                return subprocess.run([sys.executable, "-B", "-E", "-s", "-X", "utf8", "-m", "turnrig."+module,
                                       *(str(folder/p) if not p.startswith("--") else p for p in args)],
                                      capture_output=True, encoding="utf8")

            check = ("layout.json", "poses.json", "parts.json", "--regions", "proof/regions.json")
            preflight = cli("layercheck", *check, "--report", "checked.json", "--sheets", "sheets")
            self.assertEqual(preflight.returncode, 0, preflight.stderr)
            self.assertTrue(read_json(folder/"checked.json")["passed"])
            self.assertTrue((folder/"sheets/01-zone.png").is_file())
            strokes = cli("fidelity", "strokes.json", "results")
            self.assertEqual(strokes.returncode, 0, strokes.stderr)
            self.assertEqual(strokes.stdout.strip(), "{}")
            data = read_json(folder/"parts.json")
            data["roles"]["stud"]["layer"] = "Tab"
            write_json(folder/"parts.json", data)
            negative = cli("layercheck", *check)
            self.assertEqual(negative.returncode, 1)
            self.assertIn("combined with", negative.stdout)
