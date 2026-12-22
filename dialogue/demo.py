"""A synthetic signal lamp, two options and a reversible dialogue clock."""
import json

from .cursor import advance, choose, entry, pause, restore, resume, sample, seek, validate


SCENE = {
    "id": "signal",
    "revision": 1,
    "defaults": {"glow": 0, "lift": 0},
    "common": ["ready", "ask"],
    "options": {
        "flash": {"lines": ["quick"], "result": "short"},
        "hold": {"lines": ["steady"], "result": "long"},
    },
    "lines": {
        "ready": {
            "text": "Ready?",
            "duration_ms": 700,
            "tracks": [{"channel": "glow", "owner": "test", "keys": [[0, 0], [200, .5], [400, 0]]}],
        },
        "ask": {
            "text": "Which signal?",
            "duration_ms": 800,
            "tracks": [{"channel": "lift", "owner": "prompt", "keys": [[0, 0], [300, 1], [800, 0]]}],
        },
        "quick": {
            "text": "One quick flash.",
            "duration_ms": 900,
            "tracks": [
                {"channel": "glow", "owner": "rise", "keys": [[0, 0], [300, 1]]},
                {"channel": "glow", "owner": "fade", "keys": [[300, 1], [600, 0]]},
            ],
        },
        "steady": {
            "text": "Keep it lit.",
            "duration_ms": 1200,
            "tracks": [{"channel": "glow", "owner": "hold", "keys": [[0, 0], [150, 1], [900, 1], [1200, 0]]}],
        },
    },
}


def main():
    scene = SCENE
    validate(scene)
    waiting = advance(scene, entry(scene), 5000)
    saved = json.dumps(waiting)
    print(f"After 5000 ms the clock is waiting for a {waiting['phase']}.")
    for option, branch in scene["options"].items():
        start = choose(scene, restore(scene, json.loads(saved)), option)
        frozen = pause(advance(scene, start, 450))
        loaded = restore(scene, json.loads(json.dumps(frozen)))
        current = resume(advance(scene, loaded, 1000))
        direct = seek(scene, branch["lines"][0], 450, option_id=option)
        frame = sample(scene, current)
        if current != direct or frame != sample(scene, direct):
            raise RuntimeError("saved clock and direct address disagree")
        done = advance(scene, current, 2000)
        print(f"{option} at {current['line_ms']} ms | {frame['caption']} "
              f"| glow {frame['values']['glow']:.1f} | ending {done['result']}")


if __name__ == "__main__":
    main()
