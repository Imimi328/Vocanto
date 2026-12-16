"""Speech recognition on the GPU, fully offline."""
import logging
import os
import re
import threading
import time
from difflib import SequenceMatcher
from functools import partial

import paths

paths.add_cuda_dlls()

import ctranslate2  # noqa: E402
import faster_whisper.transcribe as fw  # noqa: E402
import numpy as np  # noqa: E402
from faster_whisper import WhisperModel  # noqa: E402
from faster_whisper.vad import VadOptions, get_speech_timestamps  # noqa: E402

from hinglish import natural  # noqa: E402

log = logging.getLogger("engine")
RATE = 16000
_pad = fw.pad_or_trim
CPU_THREADS = max(4, min(8, (os.cpu_count() or 8) // 2))  # real cores, not hyperthreads
# The Hinglish model writes "nan" when it hears sound but no speech (a leftover of its training data).
NOBODY = re.compile(r"\bnan\b[.,!?]?", re.IGNORECASE)
# The same words five or more times in a row are a stuck model, not speech.
STUCK = re.compile(r"\b(\w[\w' ]{0,30}?)(?:[ ,.]+\1\b){4,}", re.IGNORECASE)
PRECISION = "int8_float16"  # same accuracy and speed as float16 in half the GPU memory
VAD = VadOptions(threshold=0.5, min_speech_duration_ms=200, min_silence_duration_ms=150, speech_pad_ms=60)


class Engine:
    def __init__(self, settings, vocabulary):
        self.settings = settings
        self.vocabulary = vocabulary
        self.lock = threading.RLock()
        self.models = {}
        self.awake = False
        self.slow = False  # no usable graphics card
        self.route = ""  # which model had the last word: "english" or "hinglish"

    def wake(self):
        """Put the models on the GPU. Instant if they are already there."""
        with self.lock:
            if self.awake:
                return
            started = time.perf_counter()
            if not self.models:
                self._load()
            else:
                for m in self.models.values():
                    m.model.load_model()
            self.awake = True
            log.info("models ready in %.1f s", time.perf_counter() - started)

    def _load(self):
        """Use the graphics card if it can run the models, otherwise the processor."""
        options = []
        if ctranslate2.get_cuda_device_count():
            able = ctranslate2.get_supported_compute_types("cuda")
            options += [("cuda", kind) for kind in (PRECISION, "int8_float32") if kind in able][:1]
        for device, kind in [*options, ("cpu", "int8")]:
            self.slow = device == "cpu"
            try:
                for name in ("hinglish", "general"):
                    self.models[name] = WhisperModel(str(paths.MODELS / name), device=device, compute_type=kind,
                                                     cpu_threads=CPU_THREADS)
                    self._run(name, np.zeros(RATE, np.float32), 1)  # the first run is slow, so get it over with
                log.info("running on %s (%s)", device, kind)
                return
            except (RuntimeError, ValueError, OSError):  # old driver, too little graphics memory...
                log.exception("cannot use %s", device)
                self.models.clear()
        raise RuntimeError("not enough free memory")

    def sleep(self):
        """Give the GPU memory back; the models wait in normal RAM."""
        with self.lock:
            if self.awake and not self.slow:
                for m in self.models.values():
                    m.model.unload_model(to_cpu=True)
                self.awake = False
                log.info("GPU memory freed")

    @staticmethod
    def find_speech(audio):
        if len(audio) < RATE // 10:
            return []
        # Someone far from the microphone is quiet, so turn them up. Not by much: silence must stay silence.
        loudest = float(np.percentile(np.abs(audio), 99.5))
        return get_speech_timestamps(np.clip(audio * min(8, max(1, 0.3 / (loudest + 1e-6))), -1, 1), VAD)

    def _run(self, name, audio, beam, hint=False):
        # A graphics card always hears 30 s, mostly padding. That takes a processor 3 s, so it gets less padding.
        fw.pad_or_trim = partial(_pad, length=min(3000, 100 * (len(audio) // RATE + 9))) if self.slow else _pad
        # The higher temperatures are only tried if the first answer looks like a stuck, repeating loop.
        segments, _ = self.models[name].transcribe(
            audio, language="en", beam_size=beam, temperature=(0.0, 0.3, 0.6), compression_ratio_threshold=2.2,
            log_prob_threshold=None, without_timestamps=True, condition_on_previous_text=False,
            hotwords=self.vocabulary.hint if hint else None)
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.8 or s.avg_logprob > -0.8)
        return STUCK.sub(r"\1", " ".join(NOBODY.sub("", text).split()))

    def _english_chance(self, audio):
        return dict(self.models["general"].detect_language(audio)[2]).get("en", 0)

    def transcribe(self, audio, preview=False):
        """Hindi and mixed speech come back as Hinglish, English as English.

        Language detection alone is fooled by mixed speech, and the general model then translates the
        Hindi. So the Hinglish model always goes first, and the general model (better at pure English)
        only replaces it when both heard roughly the same words. Only the general model is told the user's
        words: the hint makes the Hinglish model hear them in plain noise.
        """
        with self.lock:
            return self.vocabulary.apply(self._transcribe(audio, preview))

    def heard(self, audio):
        """What each model makes of a word without being told what to expect. Used for teaching."""
        with self.lock:
            return {re.sub(r"[^\w\s]", "", self._run(name, audio, 5)).strip() for name in self.models} - {""}

    def _transcribe(self, audio, preview):
        mode = self.settings["language"]
        self.route = "english"
        if mode == "english":
            # In noise, the general model writes "Thank you" or repeats the user's words it was told to expect.
            # The Hinglish model stays silent, so it decides whether anybody is talking.
            rough = self._run("hinglish", audio, 1)
            if not rough:
                return ""
            text = self._run("general", audio, 1 if preview else 5, hint=True)
            if not self.vocabulary.plausible(text, rough):
                text = self._run("general", audio, 1 if preview else 5)
            return tidy(text)
        text = self._run("hinglish", audio, 1 if preview else 5)
        if text and not preview:
            # Also needed for Hindi: only the general model is told the user's words.
            second = self._run("general", audio, 5, hint=True) if mode == "auto" or self.vocabulary.hint else ""
            if not self.vocabulary.plausible(second, text):
                second = self._run("general", audio, 5)
            if mode == "auto" and same_words(text, second) > 0.6 and self._english_chance(audio) > 0.8:
                return tidy(second)
            self.route = "hinglish"
            text = self.vocabulary.confirm(self.vocabulary.apply(text), second)
        return natural(text) if self.settings["natural_spelling"] else text


def same_words(a, b):
    a, b = (re.findall(r"\w+", t.lower()) for t in (a, b))
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def tidy(text):
    """The general model sometimes drops the capital and the full stop."""
    text = text[:1].upper() + text[1:]
    return text if not text or text[-1] in ".?!,:;…\"'" else text + "."
