"""Vocanto: Win+H dictation that runs entirely on this PC."""
import paths  # first: sets cache folders

import ctypes
import hashlib
import logging
import os
import subprocess
import sys
import threading
import time
import winreg
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QCursor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import dictation
import speakers
import updater
from engine import Engine
from message import Message
from overlay import MODES, Overlay
from polish import Polisher
from settings import Settings
from typer import Editor
from vocab import Vocabulary
from words import WordsWindow

log = logging.getLogger("app")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "LocalVoiceTyping"  # from before the app was called Vocanto; changing it would break updates
APP_PATH = os.path.abspath(__file__)
VERSION = updater.VERSION
QUIET_BEFORE_RESTART = 300  # seconds without dictation before an update restarts the app
LOUDNESS = {0: "Leave as they are", 6: "A little quieter", 12: "Quieter", 20: "Almost silent"}  # decibels


def mic_icon(active=False):
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 138, 76) if active else QColor(36, 38, 43))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 16, 16)
    p.setBrush(Qt.white)
    p.drawRoundedRect(QRectF(25, 13, 14, 25), 7, 7)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(Qt.white, 4, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(QRectF(18, 20, 28, 26), 180 * 16, 180 * 16)
    p.drawLine(QPointF(32, 46), QPointF(32, 52))
    p.end()
    return QIcon(pix)


def python(name):
    """The copy of Python that came with the app, with or without a console."""
    return os.path.join(os.path.dirname(sys.executable), name)


def run_command():
    return f'"{python("pythonw.exe")}" -E -s "{APP_PATH}"'


def starts_with_windows():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return APP_PATH.lower() in winreg.QueryValueEx(k, RUN_NAME)[0].lower()
    except OSError:
        return False


def set_starts_with_windows(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if on:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, run_command())
        else:
            winreg.DeleteValue(k, RUN_NAME)


class App(QObject):
    hotkey = Signal()
    stop = Signal()
    level = Signal(float)
    preview = Signal(str)
    typed = Signal(str)
    ended = Signal(object, str)
    failed = Signal(str)
    ready = Signal()
    news = Signal(str)
    updated = Signal(str)

    def __init__(self):
        super().__init__()
        self.settings = Settings()
        self.vocabulary = Vocabulary(self.settings["words"])
        self.engine = Engine(self.settings, self.vocabulary)
        self.polisher = Polisher(self.settings["free_gpu_after_minutes"]) if self.settings["clean_up"] else None
        self.message = Message(Editor(), self.vocabulary, self.polisher and self.polisher.polish)
        self.session = None
        self.restart = False
        self.words_window = None
        self.overlay = Overlay()
        self.overlay.finish.connect(self.finish)
        self.overlay.cancel.connect(self.cancel)
        self.overlay.next_mode.connect(self.next_mode)
        self.hotkey.connect(self.toggle)
        self.stop.connect(self.finish)
        self.level.connect(self.overlay.set_level)
        self.preview.connect(self.overlay.set_text)
        self.typed.connect(lambda t: self.overlay.set_text(t, "typed"))
        self.ended.connect(self.on_ended)
        self.failed.connect(lambda m: self.tray.showMessage("Vocanto", m, QSystemTrayIcon.Warning))
        self.ready.connect(self.welcome)
        self.news.connect(lambda m: self.tray.showMessage("Vocanto", m, self.icons[1], 8000))
        self.updated.connect(self.on_updated)
        self.icons = mic_icon(), mic_icon(True)
        self.build_tray()
        self.idle = QTimer(self, singleShot=True, timeout=self.engine.sleep)
        self.start_idle_timer()
        self.start_hook()
        threading.Thread(target=self.load, daemon=True).start()
        self.last_used = 0
        self.start_again = False  # once the app has quit
        self.updater = updater.Updater(self.settings, self.updated.emit, self.news.emit)
        if self.polisher:
            self.polisher.warm_up()

    def load(self):
        try:
            self.engine.wake()
            if self.settings.first_run:
                self.ready.emit()
        except Exception as e:
            log.exception("model failed to load")
            self.failed.emit(f"The speech model could not load: {e}")

    def welcome(self):
        text = "Click where you want to write, press Win+H and talk. Tap Shift to finish."
        if self.engine.slow:
            text += " Without a recent NVIDIA graphics card, text appears after each pause and takes a few seconds."
        self.tray.showMessage("Vocanto is ready", text, self.icons[1], 12000)

    def on_updated(self, version):
        """The new version is in place. Switch to it when nobody is dictating."""
        self.restart_timer = QTimer(self, interval=5000, timeout=self.restart_if_quiet)
        self.restart_timer.start()

    def restart_if_quiet(self):
        window_open = self.words_window is not None and self.words_window.isVisible()
        if not self.session and not window_open and time.monotonic() - self.last_used > QUIET_BEFORE_RESTART:
            self.start_again = True
            QApplication.quit()

    def say_hello(self):
        self.tray.showMessage("Vocanto is already running",
                              "Click where you want to write, press Win+H and talk. Tap Shift to finish.", self.icons[1], 8000)

    # --- Win+H ---
    def start_hook(self):
        self.hook = subprocess.Popen([python("python.exe"), "-I", os.path.join(os.path.dirname(APP_PATH), "hotkey.py")],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self.read_hook, daemon=True).start()

    def read_hook(self):
        for line in self.hook.stdout:
            word = line.strip()
            if word == b"toggle":
                self.hotkey.emit()
            elif word == b"stop":
                self.stop.emit()
            elif word == b"clicked" and self.overlay.isVisible() and self.overlay.geometry().contains(QCursor.pos()):
                self.tell_hook(b"w")  # a click on our own popup does not move the text cursor
            elif word in (b"touched", b"clicked"):
                self.message.let_go()
                if self.session:
                    self.tell_hook(b"w")
            else:
                log.info("hotkey: %s", line.decode().strip())
        log.warning("hotkey process ended")
        self.failed.emit("Win+H stopped working. Quit and start Vocanto again.")

    def tell_hook(self, command):
        try:
            self.hook.stdin.write(command)
            self.hook.stdin.flush()
        except OSError:
            pass

    # --- dictation ---
    def toggle(self):
        if self.session and self.session.stopping.is_set():
            self.restart = True  # still writing the last words; begin again right after
        elif self.session:
            self.finish()
        else:
            self.start()

    def start(self):
        self.idle.stop()
        self.tell_hook(b"aw")
        if self.polisher:
            self.polisher.warm_up()
        self.overlay.open(self.settings["language"])
        self.tray.setIcon(self.icons[1])
        s = dictation.Session(self.engine, self.settings, self.message, self.level.emit, self.preview.emit,
                              self.typed.emit, lambda error: self.ended.emit(s, error))
        self.session = s
        s.start()

    def finish(self):
        if self.session:
            self.tell_hook(b"i")
            self.session.finish()
            self.overlay.close_soon()  # at once; the last words are still typed

    def cancel(self):
        if self.session:
            self.tell_hook(b"i")
            self.session.cancel()
        self.overlay.close_soon()

    def on_ended(self, session, error):
        if session is not self.session:
            return
        self.session = None
        self.last_used = time.monotonic()
        self.tell_hook(b"i")
        if error and not self.overlay.isVisible():
            self.overlay.open(self.settings["language"])
        self.overlay.close_soon(error)
        self.tray.setIcon(self.icons[0])
        self.start_idle_timer()
        if self.restart:
            self.restart = False
            self.start()

    def start_idle_timer(self):
        if self.settings["free_gpu_after_minutes"]:
            self.idle.start(int(self.settings["free_gpu_after_minutes"] * 60_000))

    def next_mode(self):
        names = list(MODES)
        self.set_mode(names[(names.index(self.settings["language"]) + 1) % len(names)])

    def set_mode(self, mode):
        self.settings.put("language", mode)
        self.overlay.set_mode(mode)

    def open_words(self):
        if self.words_window is None:
            self.words_window = WordsWindow(self.settings, self.engine, self.icons[0], self.set_words)
        self.words_window.show()
        self.words_window.raise_()
        self.words_window.activateWindow()

    def set_words(self, words):
        self.settings.put("words", words)
        self.vocabulary.set(words)

    # --- tray ---
    def build_tray(self):
        self.tray = QSystemTrayIcon(self.icons[0], self)
        self.tray.setToolTip("Vocanto (Win+H)")
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.fill_menu)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda why: why == QSystemTrayIcon.Trigger and self.toggle())
        self.tray.show()

    def fill_menu(self):
        m = self.menu
        m.clear()
        m.addAction("Stop dictation\tShift" if self.session else "Start dictation\tWin+H", self.toggle)
        m.addSeparator()
        self.choices(m.addMenu("Language"), MODES, self.settings["language"], self.set_mode)
        m.addAction("My words…", self.open_words)
        mics = {"": "Windows default", **{n: n for n in dictation.microphones()}}
        self.choices(m.addMenu("Microphone"), mics, self.settings["microphone"],
                     lambda n: self.settings.put("microphone", n))
        m.addSeparator()
        self.choices(m.addMenu("Other sounds while I talk"), LOUDNESS, self.settings["lower_speakers_by"],
                     lambda by: self.settings.put("lower_speakers_by", by))
        auto = QAction("Start with Windows", m, checkable=True, checked=starts_with_windows())
        auto.toggled.connect(set_starts_with_windows)
        m.addAction(auto)
        update = QAction("Update automatically", m, checkable=True, checked=self.settings["update_automatically"])
        update.toggled.connect(lambda on: self.settings.put("update_automatically", on))
        m.addAction(update)
        m.addAction("Check for updates", self.updater.check_now)
        m.addAction("Open settings file", lambda: os.startfile(paths.SETTINGS))
        m.addSeparator()
        m.addAction(f"Vocanto {VERSION} by Emogi").setEnabled(False)
        m.addAction("Quit (gives Win+H back to Windows)", QApplication.quit)

    @staticmethod
    def choices(menu, options, current, choose):
        group = QActionGroup(menu)
        for key, label in options.items():
            a = QAction(label, menu, checkable=True, checked=key == current)
            a.triggered.connect(lambda _=False, k=key: choose(k))
            group.addAction(a)
            menu.addAction(a)


def is_there(kernel32, mutex):
    handle = kernel32.OpenMutexW(0x00100000, False, mutex)
    if handle:
        kernel32.CloseHandle(handle)
    return bool(handle)


def main():
    if "--self-test" in sys.argv:  # all parts were loaded at the top; used before switching to an update
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(paths.LOG, maxBytes=300_000, backupCount=1, encoding="utf-8")])
    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    sys.excepthook = lambda *e: log.error("crash", exc_info=e)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    lock = kernel32.CreateMutexW(None, False, "LocalVoiceTyping")
    already_running = ctypes.get_last_error() == 183
    after_update = "--after-update" in sys.argv
    for _ in range(300):  # the old version is still closing
        if not (after_update and already_running):
            break
        kernel32.CloseHandle(lock)
        time.sleep(0.1)
        lock = kernel32.CreateMutexW(None, False, "LocalVoiceTyping")
        already_running = ctypes.get_last_error() == 183
    this_copy = hashlib.sha1(APP_PATH.lower().encode()).hexdigest()[:12]
    stop = kernel32.CreateEventW(None, True, False, f"LocalVoiceTypingQuit-{this_copy}")
    hello = kernel32.CreateEventW(None, False, False, "LocalVoiceTypingHello")
    if "--quit" in sys.argv:  # used by the installer and the uninstaller
        alive = f"LocalVoiceTypingAlive-{this_copy}"
        if is_there(kernel32, alive):
            kernel32.SetEvent(stop)
            for _ in range(200):  # its files can only be replaced once it is gone
                if not is_there(kernel32, alive):
                    break
                time.sleep(0.1)
        return
    if already_running:
        kernel32.SetEvent(hello)
        return
    alive = kernel32.CreateMutexW(None, False, f"LocalVoiceTypingAlive-{this_copy}")
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LocalVoiceTyping")
    kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x8000)  # above normal, so dictation keeps up on a busy PC
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    app = App()
    threading.Thread(target=speakers.restore_after_crash, daemon=True).start()

    def check_requests():
        if kernel32.WaitForSingleObject(stop, 0) == 0:
            qt.quit()
        elif kernel32.WaitForSingleObject(hello, 0) == 0:
            app.say_hello()

    requests = QTimer()
    requests.timeout.connect(check_requests)
    requests.start(500)
    log.info("started %s", VERSION)
    if after_update:
        app.news.emit(f"Updated to version {VERSION}.")
        threading.Thread(target=updater.tidy_up, daemon=True).start()
    qt.exec()
    app.hook.stdin.close()
    if app.polisher and app.polisher.process:
        app.polisher.process.kill()
        app.polisher.process.wait(5)
    kernel32.CloseHandle(lock)
    kernel32.CloseHandle(alive)
    if app.start_again:
        subprocess.Popen([python("pythonw.exe"), "-E", "-s", APP_PATH, "--after-update"], close_fds=True)
    os._exit(0)


if __name__ == "__main__":
    main()
