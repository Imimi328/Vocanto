"""Removes whatever the PC's speakers are playing from the microphone signal, leaving the user's voice."""
import logging
import threading
import warnings

import numpy as np
from pywebrtc_audio import AudioProcessor

RATE = 16000
FRAME = RATE // 50
LEAD = 4 * FRAME  # the canceller must get the speaker sound before its echo, so the mic waits 80 ms
QUIET = 1e-4  # -80 dB: nothing is playing
log = logging.getLogger("echo")


class EchoCanceller:
    """Call clean() with every microphone block."""

    def __init__(self, loopback=True, use_windows=False):
        self.far = np.zeros(0, np.float32)
        self.near = np.zeros(LEAD, np.float32)
        self.filtered = np.zeros(0, np.float32)  # the same microphone with the speakers removed by Windows
        self.use_windows = use_windows
        self.hold = 0  # samples left to keep cancelling after the speakers go quiet (room echo)
        self.lock = threading.Lock()
        self.running = True
        self.processor = AudioProcessor(sample_rate=RATE, echo_cancellation=True, noise_suppression=False,
                                        auto_gain_control=False)
        if loopback:
            threading.Thread(target=self._listen_to_speakers, daemon=True).start()

    def close(self):
        self.running = False

    def feed(self, block):
        with self.lock:
            # Never let the two streams drift more than a moment apart.
            self.far = np.concatenate([self.far, block])[-RATE // 4:]

    def feed_filtered(self, data, frames, when, status):
        with self.lock:
            self.filtered = np.concatenate([self.filtered, data[:, 0]])[-RATE // 4:]

    def _listen_to_speakers(self):
        try:
            import soundcard
            warnings.filterwarnings("ignore", module="soundcard")
            speaker = soundcard.default_speaker()
            mic = soundcard.get_microphone(speaker.id, include_loopback=True)
            with mic.recorder(samplerate=RATE, channels=1, blocksize=FRAME) as recorder:
                while self.running:
                    self.feed(recorder.record(numframes=FRAME)[:, 0].astype(np.float32))
        except Exception:  # dictation still works without it
            log.exception("cannot hear the speakers, so echo is not removed")

    def clean(self, block):
        n = len(block)
        with self.lock:
            far, self.far = self.far[:n], self.far[n:]
            filtered, self.filtered = self.filtered[:n], self.filtered[n:]
        far = np.pad(far, (0, n - len(far)))
        self.near = np.concatenate([self.near, block])
        near, self.near = self.near[:n], self.near[n:]
        if np.sqrt(np.mean(far * far)) > QUIET:
            self.hold = RATE // 2
        windows_did_it = self.use_windows and len(filtered) == n
        cleaned = filtered if windows_did_it else self.processor.process(near, far)
        if self.hold <= 0:
            return near  # nothing playing: leave the voice untouched
        self.hold -= n
        return cleaned.astype(np.float32)
