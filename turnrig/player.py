"""Optional readback client for the separately installed PSD2Live 3.6.7 renderer.

ABI reference: https://github.com/tsunehimatoi/psd2live/blob/v3.6.7/native/live2d_renderer/include/live2d_renderer.h
The bridge owns one global offscreen device. Use one invocation per process.
"""
from __future__ import annotations

import ctypes as ct
import math
from contextlib import contextmanager
from pathlib import Path

from .model import require
from .runtime import inventory


def _load(file):
    dll = ct.CDLL(str(file))
    handle, value, integer, text = ct.c_void_p, ct.c_float, ct.c_int, ct.c_char_p
    signatures = {
        "InitOffscreen": (integer,), "Shutdown": (None,), "GetLastError": (text,),
        "CreateModel": (handle, text), "DestroyModel": (None, handle),
        "StartMotion": (integer, handle, text, integer, integer),
        "Update": (None, handle, value), "RefreshModel": (None, handle),
        "SetParameterValue": (None, handle, text, value),
        "GetParameterValue": (value, handle, text),
        "RenderToRgba": (integer, handle, integer, integer, value, value, value, ct.POINTER(ct.c_ubyte)),
    }
    for key, (result, *inputs) in signatures.items():
        symbol = getattr(dll, "Live2D_" + key)
        symbol.argtypes, symbol.restype = inputs, result
    return dll


def _success(lib, ok):
    if not ok:
        reason = lib.Live2D_GetLastError() or b"native operation failed"
        raise RuntimeError(reason.decode("utf-8", errors="replace"))


class Playback:
    def __init__(self, lib, model):
        self._lib = lib
        self._model = model

    def play(self, group, index=0):
        require(isinstance(group, str) and group and 0 <= index < 2**31, "invalid motion")
        _success(self._lib, self._lib.Live2D_StartMotion(self._model, group.encode(), index, 3))

    def advance(self, seconds):
        require(math.isfinite(seconds) and seconds > 0, "invalid frame duration")
        self._lib.Live2D_Update(self._model, seconds)

    def sample(self, names):
        return {n: self._lib.Live2D_GetParameterValue(self._model, n.encode()) for n in names}

    def draw(self, values, width, height):
        for key, value in values.items():
            require(math.isfinite(value), "nonfinite input: " + key)
            self._lib.Live2D_SetParameterValue(self._model, key.encode(), value)
        self._lib.Live2D_RefreshModel(self._model)
        return self.frame(width, height)

    def frame(self, width, height):
        from PIL import Image
        require(0 < width <= 4096 and 0 < height <= 4096, "invalid preview dimensions")
        pixels = (ct.c_ubyte * (4*width*height))()
        _success(self._lib, self._lib.Live2D_RenderToRgba(self._model, width, height, 1, 0, 0, pixels))
        rgba = Image.frombytes("RGBa", (width, height), bytes(pixels)).convert("RGBA")
        require(rgba.getbbox() is not None, "empty native frame")
        return rgba


@contextmanager
def opened(bridge, model):
    path = Path(model).resolve(strict=True)
    inventory(path)
    lib = _load(Path(bridge).resolve(strict=True))
    _success(lib, lib.Live2D_InitOffscreen())
    try:
        handle = lib.Live2D_CreateModel(str(path).encode("utf-8"))
        _success(lib, handle)
        try:
            yield Playback(lib, handle)
        finally:
            lib.Live2D_DestroyModel(handle)
    finally:
        lib.Live2D_Shutdown()
