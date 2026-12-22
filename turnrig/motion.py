"""Bake a sequence sampled at times i/fps into linear Cubism parameter curves."""
from math import isfinite
from .model import require


def motion(rows, fps, parameters, fade=0, *, loop=False):
    """The last sample is the endpoint. Supply fps * seconds + 1 samples."""
    require(len(rows) >= 2 and rows[0] and isfinite(fps) and fps > 0, "invalid sampling")
    require(isfinite(fade) and fade >= 0, "invalid fade time")
    require(all(row.keys() == rows[0].keys() for row in rows), "inconsistent frame channels")
    curves = []
    for channel in rows[0]:
        require(channel in parameters, "unknown parameter: " + channel)
        low, high = parameters[channel]["min"], parameters[channel]["max"]
        keys = []
        for i, row in enumerate(rows):
            v = row[channel]
            require(isfinite(v) and low <= v <= high, f"{channel} outside range at frame {i}")
            if i:
                keys.append(0)  # Linear segment
            keys.extend([i / fps, float(v)])
        curves.append(dict(Target="Parameter", Id=channel, Segments=keys))
    n = len(curves)
    meta = dict(Duration=(len(rows)-1)/fps, Fps=fps, Loop=bool(loop), AreBeziersRestricted=True,
                CurveCount=n, TotalSegmentCount=n*(len(rows)-1), TotalPointCount=n*len(rows),
                UserDataCount=0, TotalUserDataSize=0, FadeInTime=fade, FadeOutTime=fade)
    return {"Version": 3, "Meta": meta, "Curves": curves, "UserData": []}
