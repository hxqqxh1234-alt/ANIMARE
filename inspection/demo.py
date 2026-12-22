"""Build synthetic declarations in a temporary directory and inspect them."""
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import zlib

from .audit import scan


def pixel():
    def chunk(tag, body):
        return pack(">I", len(body)) + tag + body + pack(">I", zlib.crc32(tag + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"\0\x19\x38\x52")) + chunk(b"IEND", b""))


def save(file, data):
    file.write_text(json.dumps(data), encoding="utf-8")


def fixture(root):
    """Use an empty temporary directory. The MOC3 header stub cannot be played."""
    model = root / "sample.model3.json"
    authoring = root / "bounds.json"
    client = root / "mapping.json"
    (root / "pixel.png").write_bytes(pixel())
    (root / "header.stub").write_bytes(b"MOC3" + bytes(12))
    ids = ["Pulse", "Tilt", "Swing"]
    save(root / "display.json", dict(Parameters=[dict(Id=pid) for pid in ids]))
    save(authoring, dict(parameters=[dict(id=pid, min=-1, default=0, max=1) for pid in ids]))
    save(client, dict(FileReferences=dict(Model=model.name), ParameterSettings=[
        dict(Input="TestSignal", OutputLive2D="Tilt", OutputRangeLower=-1, OutputRangeUpper=1)]))
    save(root / "physics.json", dict(Version=3, PhysicsSettings=[
        dict(Id="Follow", Input=[dict(Source=dict(Target="Parameter", Id="Tilt"))],
             Output=[dict(Destination=dict(Target="Parameter", Id="Swing"))])]))
    clips = []
    for pid in ("Pulse", "Tilt"):
        filename = pid + ".json"
        clips.append(dict(File=filename))
        save(root / filename, dict(Version=3, Meta=dict(Duration=1, Fps=30, Loop=False, CurveCount=1,
                                                      TotalSegmentCount=1, TotalPointCount=2),
                                   Curves=[dict(Target="Parameter", Id=pid, Segments=[0, 0, 0, 1, .5])]))
    save(root / "bias.json", dict(Type="Live2D Expression",
                                 Parameters=[dict(Id="Pulse", Value=.25, Blend="Overwrite")]))
    refs = dict(Moc="header.stub", Textures=["pixel.png"], DisplayInfo="display.json", Physics="physics.json",
                Motions={"Test": clips}, Expressions=[dict(Name="Bias", File="bias.json")])
    save(model, dict(Version=3, FileReferences=refs))
    return model, authoring, client


def main():
    with TemporaryDirectory() as tmp:
        files = fixture(Path(tmp))
        report = scan(*files, required=["Swing"], require_mapped=["Tilt"])
        probe = scan(*files, require_mapped=["Swing"])
        print(json.dumps(dict(status=report["status"], physics_status=report["physics_status"],
                              writers={k: v["drivers"] for k, v in report["parameters"].items()},
                              pairs=report["pairs"], mapping_probe=probe["issues"]), indent=2))
        if report["status"] != "declared" or [i["code"] for i in probe["issues"]] != ["not_mapped"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
