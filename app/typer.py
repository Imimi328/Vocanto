"""Types into whatever window has focus, and can go back to correct what it typed. Never touches the clipboard."""
import ctypes
import os
import threading
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = wintypes.HWND
MODIFIERS = (0x5B, 0x5C, 0x10, 0x11, 0x12)
VK_BACK = 0x08
OUR_TYPING = 0x56544B  # lets hotkey.py tell our keys from the user's


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):  # only here so INPUT has the right size
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _press(keys):
    """keys: list of (virtual key, unicode unit)."""
    for i in range(0, len(keys), 16):
        chunk = keys[i:i + 16]
        events = (INPUT * (2 * len(chunk)))()
        for j, (vk, unit) in enumerate(chunk):
            for k in (0, 1):  # down, up
                e = events[2 * j + k]
                e.type = 1
                e.ki = KEYBDINPUT(vk, unit, (0 if vk else 0x0004) | (0x0002 if k else 0), 0, OUR_TYPING)
        if user32.SendInput(len(events), events, ctypes.sizeof(INPUT)) != len(events):
            raise RuntimeError("Windows blocked typing into this app")
        time.sleep(0.004)


class Editor:
    """Remembers the message it has typed so the message can be revised in place.

    As soon as the user types, clicks or changes window, release() lets go of that text:
    from then on it is theirs, and backspacing over it could destroy something.
    """

    def __init__(self):
        self.lock = threading.RLock()
        self.window = None
        self.shown = ""
        self.interrupted = False  # set the moment the user acts, even while show() is waiting below

    @property
    def holding(self):
        """True while the typed text is certainly still right in front of the cursor."""
        return bool(self.shown) and self.window == user32.GetForegroundWindow()

    def release(self):
        with self.lock:
            self.shown = ""
            self.interrupted = False

    def show(self, text):
        """Make the message read `text`, retyping only from the first difference. False if it was let go."""
        with self.lock:
            # With Win or Ctrl still held the letters would fire shortcuts.
            deadline = time.monotonic() + 3
            while any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in MODIFIERS) and time.monotonic() < deadline:
                time.sleep(0.01)
            if self.interrupted:
                return True
            if self.shown and not self.holding:
                self.shown = ""
                return False
            self.window = user32.GetForegroundWindow()
            same = len(os.path.commonprefix([self.shown, text]))
            removed, added = self.shown[same:], text[same:]
            keys = [(VK_BACK, 0)] * len(removed)
            raw = added.encode("utf-16-le")
            keys += [(0, int.from_bytes(raw[i:i + 2], "little")) for i in range(0, len(raw), 2)]
            self.shown = text
            _press(keys)
            return True
