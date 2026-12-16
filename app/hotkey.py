"""Watches the keyboard for the main app. Runs as its own tiny process so a key press never waits on it.

Tells the app (one word per line):
  toggle   Win+H was pressed; Windows does not get to see it
  stop     Shift was tapped on its own while dictating
  touched  the user typed something, so the text cursor may have moved. Never says which key.
  clicked  the same, with the mouse
The app sends back:
  a / i    dictating / not dictating
  w        report the next touched or clicked
When the app goes away this exits too, and Win+H belongs to Windows again: nothing in the system is changed.
"""
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL = 13
KEY_DOWN = (0x0100, 0x0104)
VK_H, VK_LWIN, VK_RWIN = 0x48, 0x5B, 0x5C
VK_SHIFT, VK_CONTROL, VK_ALT = 0x10, 0x11, 0x12
SHIFTS = (VK_SHIFT, 0xA0, 0xA1)
MODIFIERS = SHIFTS + (VK_LWIN, VK_RWIN, VK_CONTROL, 0xA2, 0xA3, VK_ALT, 0xA4, 0xA5)
MOUSE_BUTTONS = (0x01, 0x02, 0x04)
VK_DUMMY = 0xE8  # unassigned key
OUR_TYPING = 0x56544B  # typer.py marks its own keys with this
LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]

h_is_ours = False
dictating = False
shift_alone = False
watching = threading.Event()


def held(vk):
    return user32.GetAsyncKeyState(vk) & 0x8000


def say(word):
    os.write(1, word + b"\n")


def touched(how=b"touched"):
    if watching.is_set():
        watching.clear()
        say(how)


def on_key(code, wparam, lparam):
    global h_is_ours, shift_alone
    if code == 0:
        key = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
        vk, down = key.vkCode, wparam in KEY_DOWN
        if key.dwExtraInfo == OUR_TYPING or vk == VK_DUMMY:
            return user32.CallNextHookEx(None, code, wparam, lparam)
        if vk == VK_H:
            if down:
                if h_is_ours:
                    return 1  # auto-repeat
                if (held(VK_LWIN) or held(VK_RWIN)) and not (held(VK_SHIFT) or held(VK_CONTROL) or held(VK_ALT)):
                    h_is_ours = True
                    # Another key during Win stops the Start menu opening when Win is released.
                    user32.keybd_event(VK_DUMMY, 0, 0, 0)
                    user32.keybd_event(VK_DUMMY, 0, 2, 0)
                    say(b"toggle")
                    return 1
            elif h_is_ours:
                h_is_ours = False
                return 1
        if vk in SHIFTS:
            if down:
                shift_alone = dictating
            elif shift_alone:
                shift_alone = False
                say(b"stop")
        elif down:
            shift_alone = False
            if vk not in MODIFIERS:
                touched()
    return user32.CallNextHookEx(None, code, wparam, lparam)


def watch_mouse():
    """Looks for clicks only while asked to, so there is no mouse hook to slow a game down."""
    global shift_alone
    while True:
        watching.wait()
        if any(held(b) for b in MOUSE_BUTTONS):
            shift_alone = False
            touched(b"clicked")
        time.sleep(0.015)


def listen_to_app():
    global dictating
    while data := os.read(0, 64):
        for command in data:
            if command == ord("w"):
                watching.set()
            elif command in b"ai":
                dictating = command == ord("a")
    os._exit(0)


def main():
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x80)  # high: every keystroke passes through here
    threading.Thread(target=listen_to_app, daemon=True).start()
    threading.Thread(target=watch_mouse, daemon=True).start()
    proc = HOOKPROC(on_key)
    if not user32.SetWindowsHookExW(WH_KEYBOARD_LL, proc, kernel32.GetModuleHandleW(None), 0):
        sys.exit(f"hook failed: {ctypes.get_last_error()}")
    say(b"ready")
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        pass


if __name__ == "__main__":
    main()
