"""Build a non-character fixture for the complete authoring path. No downloads or editor."""
from __future__ import annotations
import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw

from turnrig.bundle import freeze
from turnrig.model import Plan, write_json
from turnrig.motion import motion


def make(root: Path):
    root.mkdir(parents=True, exist_ok=False)
    source = root/"source"
    source.mkdir()
    plan = Plan("Beacon")
    plan.spec["settings"]["atlasSize"] = 1024
    layout = dict(format="psd2live-layout", version=1, name="Beacon",
                  canvas=dict(width=512, height=512), layers=[])

    def plate(name, x, y, w, h, color, radius):
        im = Image.new("RGBA", (w, h))
        pen = ImageDraw.Draw(im)
        pen.rounded_rectangle((0, 0, w-1, h-1), radius, fill=color)
        im.save(source/(name + ".png"))
        layout["layers"].append(dict(id=name, name=name, tags=[],
            rect=dict(left=x, top=y, width=w, height=h),
            image=dict(path=name + ".png", width=w, height=h)))

    plate("Case", 42, 146, 428, 220, "#103739", 100)
    plate("Channel", 68, 172, 376, 168, "#b8e7d5", 78)
    plate("Pointer", 196, 196, 120, 120, "#f9a54d", 60)
    plate("Light", 236, 218, 40, 28, "#fff6d8", 14)
    plan.param("ParamLift", -1, 1)
    plan.param("ParamSlide", -1, 1)
    plan.spec["clips"]["Pointer"] = "Channel"
    plan.spec["expressions"].append({
        "id": "raise", "name": "raise", "fade_in": 0.12, "fade_out": 0.12,
        "entries": [{"parameter": "ParamLift", "value": 0.8, "blend": "OVERWRITE"}],
    })
    # The second cage is defined in design units despite its smaller parent space.
    plan.warp("Chassis", [x["name"] for x in layout["layers"]], (24, 110, 464, 292), (4, 3),
              {"ParamLift": [-1, 0, 1]}, lambda x, y, ParamLift: (x, y - 36*ParamLift))
    plan.warp("Needle", ["Pointer", "Light"], (172, 176, 168, 160), (4, 3),
              {"ParamSlide": [-1, 0, 1]}, lambda x, y, ParamSlide: (x + 112*ParamSlide, y))
    plan.opacity(["Light"], "ParamSlide", [(-1, 0.25), (0, 1), (1, 0.6)])

    phases = [2*math.pi*i/120 for i in range(121)]
    frames = [dict(ParamSlide=math.sin(t), ParamLift=0.6*math.sin(2*t)) for t in phases]
    frames[-1] = frames[0].copy()
    clip = motion(frames, 30, plan.spec["parameters"])
    write_json(source/"layout.json", layout, pretty=True)
    write_json(source/"poses.json", plan.spec, pretty=True)
    write_json(source/"Sweep.motion3.json", clip)
    write_json(source/"groups.json", {"Test": [{"File": "Sweep.motion3.json",
                                                 "FadeInTime": 0, "FadeOutTime": 0}]})
    write_json(root/"stills.json", {"center": {}, "left": {"ParamSlide": -1},
        "right": {"ParamSlide": 1}, "both": {"ParamLift": 1, "ParamSlide": 1}}, pretty=True)
    return freeze(source/"layout.json", source/"poses.json", root/"v01/input",
                  motions=source/"groups.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path, help="new disposable case, e.g. private/beacon")
    print(make(parser.parse_args().case))
