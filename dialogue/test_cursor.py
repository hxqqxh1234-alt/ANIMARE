"""Check every integer address in the synthetic scene, including both branches."""
from copy import deepcopy
import json
import unittest

from dialogue.cursor import advance, choose, entry, pause, restore, resume, sample, seek, validate
from dialogue.demo import SCENE


class ClockTests(unittest.TestCase):
    def setUp(self):
        self.scene = deepcopy(SCENE)
        validate(self.scene)
        self.start = entry(self.scene)
        self.choice = advance(self.scene, self.start, 1500)

    def roundtrip(self, cursor):
        return restore(self.scene, json.loads(json.dumps(cursor)))

    def test_step_seek_and_save_agree_at_every_millisecond(self):
        scene = self.scene
        paths = [(None, self.start, scene["common"])]
        for option, branch in scene["options"].items():
            paths.append((option, choose(scene, self.choice, option), branch["lines"]))
        checked = 0
        for option, start, sequence in paths:
            step = start
            elapsed = 0
            for line_id in sequence:
                for ms in range(scene["lines"][line_id]["duration_ms"]):
                    direct = seek(scene, line_id, ms, option_id=option)
                    saved = self.roundtrip(step)
                    self.assertEqual(direct, step)
                    self.assertEqual(direct, saved)
                    self.assertEqual(direct, advance(scene, start, elapsed))
                    self.assertEqual(sample(scene, direct), sample(scene, saved))
                    step = advance(scene, step, 1)
                    elapsed += 1
                    checked += 1
            self.assertEqual(step["phase"], "choice" if option is None else "done")
            self.assertEqual(step, self.roundtrip(step))
        self.assertEqual(checked, 3600)

    def test_cross_line_and_wait_without_preselection(self):
        scene = self.scene
        self.assertEqual(advance(scene, self.start, 700), seek(scene, "ask"))
        self.assertEqual(advance(scene, self.start, 1499), seek(scene, "ask", 799))
        self.assertEqual(self.choice["phase"], "choice")
        self.assertEqual(self.choice, advance(scene, self.start, 5000))
        self.assertEqual(self.choice, advance(scene, self.choice, 5000))
        self.assertIsNone(self.choice["option_id"])
        branch = choose(scene, self.choice, "flash")
        self.assertEqual(branch, seek(scene, "quick", option_id="flash"))
        for state, answer in ((self.start, "flash"), (branch, "hold"), (self.choice, "missing"), (self.choice, None)):
            with self.assertRaises(ValueError):
                choose(scene, state, answer)

    def test_pause_save_resume_and_rebranch(self):
        scene = self.scene
        bookmark = self.roundtrip(self.choice)
        for option, level, result in (("flash", .5, "short"), ("hold", 1, "long")):
            start = choose(scene, self.roundtrip(bookmark), option)
            active = advance(scene, start, 450)
            frozen = pause(active)
            self.assertFalse(active["paused"])
            self.assertEqual(advance(scene, self.roundtrip(frozen), 1000), frozen)
            self.assertEqual(sample(scene, frozen), sample(scene, active))
            self.assertEqual(sample(scene, frozen)["values"]["glow"], level)
            self.assertEqual(resume(frozen), active)
            end = advance(scene, resume(frozen), 1000)
            self.assertEqual(end["result"], result)
            self.assertEqual(end, advance(scene, end, 1000))
            self.assertEqual(end, pause(end))
            self.assertEqual(sample(scene, end), sample(scene, bookmark))
        self.assertEqual(bookmark, self.choice)

    def test_exclusive_handoff_and_release(self):
        scene = self.scene
        def at(ms):
            return sample(scene, seek(scene, "quick", ms, option_id="flash"))
        self.assertEqual(at(299)["owners"], {"glow": "rise"})
        self.assertEqual(at(300)["owners"], {"glow": "fade"})
        self.assertEqual(at(300)["values"]["glow"], 1)
        self.assertAlmostEqual(at(599)["values"]["glow"], 1 / 300)
        self.assertEqual(at(600)["owners"], {})
        self.assertEqual(at(600)["caption"], "One quick flash.")
        self.assertEqual(sample(scene, self.choice), {"values": {"glow": 0, "lift": 0}, "owners": {}, "caption": ""})
        frame = sample(scene, seek(scene, "ask", 300))
        self.assertEqual(frame["values"], {"glow": 0, "lift": 1})
        frame["values"]["glow"] = 9
        self.assertEqual(scene["defaults"]["glow"], 0)

    def test_invalid_offsets_steps_and_addresses(self):
        for value in (-1, True, 1.5, "1", None):
            with self.assertRaises(ValueError):
                advance(self.scene, self.start, value)
            with self.assertRaises(ValueError):
                seek(self.scene, "ready", value)
        for line, ms, option in (("ready", 700, None), ("steady", 0, "flash"), ("quick", 0, None),
                                 ("ask", 0, "hold"), ("unknown", 0, None)):
            with self.assertRaises(ValueError):
                seek(self.scene, line, ms, option_id=option)

    def test_stale_or_forged_saved_state(self):
        branch = choose(self.scene, self.choice, "flash")
        done = advance(self.scene, branch, 900)
        bad = [None, {}, self.start | {"extra": 1}, self.start | {"revision": True},
               self.start | {"scene_id": "other"}, self.start | {"revision": 2},
               self.start | {"line_ms": 700}, self.start | {"line_ms": False}, self.start | {"paused": 0},
               self.choice | {"paused": True}, self.choice | {"line_id": "ask"},
               branch | {"option_id": "hold"}, branch | {"option_id": []}, branch | {"result": "short"},
               done | {"result": "long"}, done | {"option_id": None}, done | {"phase": "unknown"}]
        for saved in bad:
            with self.subTest(saved=saved), self.assertRaises(ValueError):
                restore(self.scene, saved)

    def test_invalid_tracks_and_paths(self):
        for changes in ({"channel": "unknown"}, {"keys": [[0, 0]]}, {"keys": [[0, 0], [0, 1]]},
                        {"keys": [[0, 0], [301, 1]]}, {"keys": [[0, 0], [901, 1]]},
                        {"keys": [[0, False], [1, 1]]}, {"keys": [[0, 0], [1, float("inf")]]}):
            with self.subTest(changes=changes):
                scene = deepcopy(self.scene)
                scene["lines"]["quick"]["tracks"][0].update(changes)
                with self.assertRaises(ValueError):
                    validate(scene)
        self.scene["options"]["hold"]["lines"] = ["quick"]
        with self.assertRaises(ValueError):
            validate(self.scene)


if __name__ == "__main__":
    unittest.main()
