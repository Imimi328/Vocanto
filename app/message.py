"""The message being dictated. It keeps everything said so far and can revise all of it."""
import logging
import re
import threading

import numpy as np

from engine import same_words

log = logging.getLogger("message")
LONGEST = 90  # words that are still open to revision; the older half is then settled, which keeps cleanup quick
KEEP = 35  # the newest words always stay open, so the next sentence has something to connect to
TRIES = 3

LONGEST_AUDIO = 25 * 16000  # the speech model hears at most 30 s at once


class Message:
    """Text on screen = settled + cleaned phrases + newer raw phrases + words still being spoken."""

    def __init__(self, editor, vocabulary, polish=None):
        self.editor, self.vocabulary, self.polish = editor, vocabulary, polish
        self.lock = threading.RLock()
        self.work = threading.Condition(self.lock)
        self.busy = False
        self.skip = 0
        self._clear()
        if polish:
            threading.Thread(target=self._keep_polishing, daemon=True).start()

    def _clear(self):
        self.settled, self.phrases, self.cleaned, self.covered, self.live = "", [], "", 0, ""
        # What gets cleaned up: [text, audio, route]. Same content as `phrases`, but phrases that a pause cut apart
        # are listened to again as one.
        self.heard = []
        self.dirty = False  # something new to clean up

    def let_go(self):
        """The user typed or clicked: what is on screen is theirs now, and a new message begins."""
        self.editor.interrupted = True
        with self.lock:
            self.skip += len(self.live.split())  # these words of the current phrase are already typed
            self._clear()
            self.editor.release()

    def begin(self):
        """Carry on with the previous message if the cursor is still right behind it."""
        with self.lock:
            self.skip = 0
            if not self.editor.holding:
                self._clear()
                self.editor.release()

    def speaking(self, words):
        with self.lock:
            if not self.skip:
                self.live = words
                self._render()

    def add(self, phrase, audio=None, route=""):
        """Shows a finished phrase. Call clean_up() afterwards. Returns the audio to listen to again, if any."""
        with self.lock:
            if self.skip:
                phrase = " ".join(phrase.split()[self.skip:])
                self.skip, audio = 0, None
            self.live = ""
            again = None
            if phrase:
                self.phrases.append(phrase)
                before = self.heard[-1] if self.heard else None
                self.heard.append([phrase, audio, route])
                if before and audio is not None and before[1] is not None \
                        and len(before[1]) + len(audio) < LONGEST_AUDIO:
                    again = np.concatenate([before[1], audio])
            self._render()
            return again

    def join(self, text, audio, route):
        """`text` is the last two phrases heard as one. Keep it unless words went missing or Hindi got translated."""
        with self.lock:
            if len(self.heard) < 2:
                return
            (first, _, route1), (second, _, route2) = self.heard[-2:]
            parts = len(first.split()) + len(second.split())
            if not 0.7 * parts <= len(text.split()) <= 1.4 * parts:
                return
            if route == "hinglish":
                fits = route1 == route2 == "hinglish"
            else:
                fits = same_words(text, f"{first} {second}") > 0.55
            if fits:
                self.heard[-2:] = [[text, audio, route]]

    def clean_up(self):
        with self.lock:
            self.dirty = True
            self.work.notify_all()

    def drop_live(self):
        with self.lock:
            self.live, self.skip = "", 0
            self._render()

    def wait_until_clean(self, timeout):
        with self.lock:
            if self.polish:
                self.work.wait_for(lambda: not self.busy and not self.dirty, timeout)

    def _render(self):
        parts = [self.settled, self.cleaned, *self.phrases[self.covered:], self.live]
        text = " ".join(p for p in parts if p)
        if text or self.editor.shown:
            if not self.editor.show(text + " " if text else ""):
                # The window changed under us. Start afresh there with only the newest words.
                newest = self.phrases[-1:] if not self.live else []
                live = self.live
                self._clear()
                self.phrases, self.live = newest, live
                self.heard = [[p, None, ""] for p in newest]
                self.editor.show(" ".join([*newest, live]).strip() + " ")

    def _polished(self, phrases):
        """The cleaned text, and whether the model answered."""
        raw = " ".join(phrases)
        if not raw:
            return "", True
        try:
            text = self.polish(raw)
            return (raw, False) if text is None else (self.vocabulary.restore(raw, text), True)
        except Exception:
            log.exception("cleanup failed")
            return raw, False

    def _keep_polishing(self):
        failures = 0
        while True:
            with self.lock:
                self.busy = False
                self.work.notify_all()
                self.work.wait_for(lambda: self.dirty and self.heard)
                self.busy, self.dirty = True, False
                phrases = self.phrases
                count, heard = len(phrases), [h[0] for h in self.heard]
            old = oldest(heard)
            before, done1 = self._polished(heard[:old])
            text, done2 = self._polished(heard[old:])
            with self.lock:
                if phrases is not self.phrases:
                    continue  # the message was let go meanwhile
                self.cleaned, self.covered = text, count
                if old:
                    self.settled = f"{self.settled} {before}".strip()
                    self.phrases, self.heard, self.covered = phrases[count:], self.heard[old:], 0
                failures = 0 if done1 and done2 else failures + 1
                if 0 < failures < TRIES:
                    self.dirty = True
                try:
                    self._render()
                except Exception:
                    log.exception("typing failed")


def oldest(phrases):
    """How many phrases from the start can be settled. 0 while the message is short."""
    sizes = [len(re.findall(r"\w+", p)) for p in phrases]
    if sum(sizes) <= LONGEST:
        return 0
    n, kept = len(sizes) - 1, sizes[-1]
    while n > 0 and kept < KEEP:
        n -= 1
        kept += sizes[n]
    return n
