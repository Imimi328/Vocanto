"""Turns the PC's sound down while the user talks, and puts it back afterwards."""
import ctypes
import json
import logging
from ctypes import POINTER, byref, c_float, c_int, c_void_p

import paths

NOTE = paths.CACHE / "speaker-volume.json"  # survives a crash, so the sound never stays low
log = logging.getLogger("speakers")
ole = ctypes.OleDLL("ole32")


def _guid(text):
    g = (ctypes.c_byte * 16)()
    ole.CLSIDFromString(ctypes.c_wchar_p(text), byref(g))
    return g


def _call(obj, slot, *args):
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    types = [type(a) if isinstance(a, ctypes._SimpleCData) else c_void_p for a in args]
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *types)(table[slot])(obj, *args)


class Volume:
    """The default speakers' volume (IAudioEndpointVolume)."""

    def __init__(self):
        try:
            ole.CoInitializeEx(None, 0)
        except OSError:
            pass  # this thread is already set up
        enum, device, self.volume = c_void_p(), c_void_p(), c_void_p()
        ole.CoCreateInstance(_guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), None, 23,
                             _guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}"), byref(enum))
        _call(enum, 4, c_int(0), c_int(1), byref(device))
        _call(device, 3, _guid("{5CDF2C82-841E-4546-9722-0CF74078229A}"), c_int(23), None, byref(self.volume))

    def _get(self, slot):
        value = c_float()
        _call(self.volume, slot, byref(value))
        return value.value

    @property
    def level(self):
        return self._get(9)

    @level.setter
    def level(self, value):
        _call(self.volume, 7, c_float(value), None)

    def lower(self, by):
        low, high, step = c_float(), c_float(), c_float()
        _call(self.volume, 20, byref(low), byref(high), byref(step))
        _call(self.volume, 6, c_float(max(low.value, self._get(8) - by)), None)


class Quiet:
    """start() and stop() must be called from the same thread."""

    def __init__(self):
        self.volume = None

    def start(self, by):
        """by: decibels. 6 is a little quieter, 20 almost silent."""
        try:
            restore_after_crash()
            volume = Volume()
            before = volume.level
            if before < 0.01:
                return
            NOTE.write_text(json.dumps({"before": before, "low": before}), encoding="utf8")
            volume.lower(by)
            self.volume, self.before, self.low = volume, before, volume.level
            NOTE.write_text(json.dumps({"before": before, "low": self.low}), encoding="utf8")
        except Exception:  # dictation still works without it
            log.exception("cannot lower the speakers")

    def stop(self):
        if self.volume:
            try:
                if abs(self.volume.level - self.low) < 0.02:  # otherwise the user changed it meanwhile: keep theirs
                    self.volume.level = self.before
                NOTE.unlink(missing_ok=True)
            except Exception:
                log.exception("cannot restore the speakers")
            self.volume = None


def restore_after_crash():
    if NOTE.exists():
        note = json.loads(NOTE.read_text(encoding="utf8"))
        volume = Volume()
        if abs(volume.level - note["low"]) < 0.02:
            volume.level = note["before"]
        NOTE.unlink(missing_ok=True)
