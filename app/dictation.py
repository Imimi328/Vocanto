"""Microphone -> phrases -> text. Runs one dictation session in a worker thread."""
import logging
import queue
import re
import sys
import threading
import time

import numpy as np
import sounddevice as sd

from echo import EchoCanceller
from engine import RATE
from speakers import Quiet

log = logging.getLogger("dictation")
MAX_PHRASE = 25 * RATE  # Whisper hears at most 30 s at once
LEAD_IN = int(0.4 * RATE)
# Windows 11 24H2 and later can remove speaker sound and room noise itself, for apps that open the mic as "speech".
WINDOWS_FILTERS = sys.getwindowsversion().build >= 26100
SPEECH = 9  # AudioCategory_Speech


def microphones():
    """Names of usable input devices."""
    wasapi = next((i for i, a in enumerate(sd.query_hostapis()) if "WASAPI" in a["name"]), None)
    return [d["name"] for d in sd.query_devices() if d["hostapi"] == wasapi and d["max_input_channels"] > 0]


def open_microphone(name, callback, filtered=None):
    # PortAudio only looks for devices once, so refresh to notice a mic plugged in later.
    sd._terminate()
    sd._initialize()
    index, wasapi = None, next(a for a in sd.query_hostapis() if "WASAPI" in a["name"])
    for i in wasapi["devices"]:
        if sd.query_devices(i)["name"] == name and sd.query_devices(i)["max_input_channels"] > 0:
            index = i
    if index is None:
        index = wasapi["default_input_device"]
    if index < 0:
        raise RuntimeError("No microphone found")
    streams = [_stream(index, callback)]
    if filtered:
        try:
            streams.append(_stream(index, filtered, SPEECH))
        except Exception:  # the ordinary microphone is enough to go on
            log.exception("no filtered microphone")
    return streams


def _stream(index, callback, category=0):
    options = sd.WasapiSettings(auto_convert=True)
    options._streaminfo.streamCategory = category
    stream = sd.InputStream(device=index, samplerate=RATE, channels=1, dtype="float32", blocksize=RATE // 50,
                            callback=callback, extra_settings=options)
    stream.start()
    return stream


class Session(threading.Thread):
    """Listens until finish() or cancel(), and feeds what it hears into the message."""

    def __init__(self, engine, settings, message, on_level, on_preview, on_typed, on_end, source=open_microphone):
        super().__init__(daemon=True)
        self.engine, self.settings, self.message = engine, settings, message
        self.on_level, self.on_preview, self.on_typed, self.on_end = on_level, on_preview, on_typed, on_end
        self.source = source
        self.echo = EchoCanceller(use_windows=WINDOWS_FILTERS) if settings["ignore_speakers"] else None
        self.last_words = []
        self.blocks = queue.SimpleQueue()
        self.stopping = threading.Event()
        self.cancelled = False
        self.mid_sentence = False

    def finish(self):
        self.stopping.set()

    def cancel(self):
        self.cancelled = True
        self.stopping.set()

    def run(self):
        error = ""
        quiet = Quiet()
        try:
            if self.settings["lower_speakers_by"]:
                quiet.start(self.settings["lower_speakers_by"])
            self._listen()
        except Exception as e:
            log.exception("session failed")
            error = str(e)
        finally:
            quiet.stop()
            if self.echo:
                self.echo.close()
        self.on_end(error)

    def _heard(self, data, frames, when, status):
        block = data[:, 0].copy()
        if self.echo:
            block = self.echo.clean(block)
        self.blocks.put(block)
        self.on_level(float(np.sqrt(np.mean(block * block))))

    def _drain(self):
        parts = []
        while not self.blocks.empty():
            parts.append(self.blocks.get())
        return parts

    def _listen(self):
        self.message.begin()
        streams = self.source(self.settings["microphone"], self._heard,
                              self.echo.feed_filtered if self.echo and WINDOWS_FILTERS else None)
        try:
            # The mic is already recording while this loads, so nothing said meanwhile is lost.
            self.engine.wake()
            buf = np.zeros(0, np.float32)
            last_voice = time.monotonic()
            last_preview = 0
            pause = int(self.settings["pause_seconds"] * RATE)
            limit = self.settings["close_after_silence_seconds"]
            while not self.stopping.is_set():
                self.stopping.wait(0.08)
                buf = np.concatenate([buf, *self._drain()])
                speech = self.engine.find_speech(buf)
                if not speech:
                    if last_preview:  # it was not speech after all
                        self.message.drop_live()
                        self.on_preview("")
                    buf = buf[-LEAD_IN:]
                    last_preview = 0
                    if limit and time.monotonic() - last_voice > limit:
                        return
                    continue
                last_voice = time.monotonic()
                if len(buf) - speech[-1]["end"] >= pause:
                    self._commit(buf)
                    buf, last_preview = buf[-LEAD_IN:], 0
                elif len(buf) > MAX_PHRASE:
                    cut = self._best_cut(speech, len(buf))
                    self._commit(buf[:cut], unfinished=True)
                    buf, last_preview = buf[cut:], 0
                elif len(buf) - last_preview > 0.5 * RATE and not self.engine.slow:
                    self._preview(buf)
                    last_preview = len(buf)
            if not self.cancelled:
                time.sleep(0.12)  # let the last word arrive
        finally:
            for stream in streams:
                stream.stop()
                stream.close()
        if not self.cancelled:
            buf = np.concatenate([buf, *self._drain()])
            if self.engine.find_speech(buf):
                self._commit(buf)
                return
        self.message.drop_live()

    def _preview(self, audio):
        text = self.engine.transcribe(audio, preview=True)
        self.on_preview(text)
        if self.settings["live_typing"]:
            # Only type words that two guesses in a row agree on, so the text does not flicker.
            words = text.split()
            agreed = 0
            while agreed < min(len(words), len(self.last_words)) and words[agreed] == self.last_words[agreed]:
                agreed += 1
            if agreed >= len(self.message.live.split()):
                self.message.speaking(" ".join(words[:agreed]))
            self.last_words = words

    @staticmethod
    def _best_cut(speech, length):
        """Middle of the longest gap between words in the second half, so no word is cut in two."""
        gaps = [(b["start"] - a["end"], (a["end"] + b["start"]) // 2) for a, b in zip(speech, speech[1:])
                if a["end"] > length // 2]
        return max(gaps)[1] if gaps else length

    def _transcribe(self, audio):
        text = self.engine.transcribe(audio)
        for wrong, right in self.settings["replacements"].items():
            text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", lambda _: right, text, flags=re.IGNORECASE)
        return text

    def _commit(self, audio, unfinished=False):
        started = time.perf_counter()
        text = self._transcribe(audio)
        if self.mid_sentence and not re.match(r"I\b", text):
            text = text[:1].lower() + text[1:]
        if unfinished:  # split only because of its length, so the full stop is not real
            text = text.rstrip(".")
        self.mid_sentence = unfinished
        log.info("%.1fs of speech -> %d characters in %.0f ms", len(audio) / RATE, len(text),
                 1000 * (time.perf_counter() - started))
        self.last_words = []
        if not text or self.cancelled:
            self.message.drop_live()
            self.on_preview("")
            return
        speech = self.engine.find_speech(audio)
        if speech and not self.mid_sentence:
            audio = audio[:speech[-1]["end"] + RATE // 5]  # without the pause, so two halves join up naturally
        again = self.message.add(text, audio, self.engine.route)
        self.on_typed(text)
        if again is not None and not self.engine.slow:
            self.message.join(self._transcribe(again), again, self.engine.route)
        self.message.clean_up()
