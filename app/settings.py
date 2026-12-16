"""User settings, stored as plain JSON next to the app."""
import copy
import json

import paths

DEFAULTS = {
    # "auto" = English stays English, Hindi becomes Hinglish. Or force "english" / "hinglish".
    "language": "auto",
    # Microphone name, or "" for the Windows default.
    "microphone": "",
    # A pause this long ends the sentence and types it.
    "pause_seconds": 0.7,
    # The popup closes by itself after this much silence. 0 = never.
    "close_after_silence_seconds": 12,
    # After this long unused, the model moves from GPU memory to normal RAM. 0 = never.
    "free_gpu_after_minutes": 3,
    # Everyday spelling (ye, nahi, chahiye) instead of textbook spelling (yah, nahin, chaahie).
    "natural_spelling": True,
    # Your own words, each with what the app heard when you taught it: {"Verilo": ["very low"]}
    "words": {},
    # Let the small cleanup model fix punctuation, grammar and "no wait, I mean..." across the whole message.
    "clean_up": True,
    # Type words while you are still speaking.
    "live_typing": True,
    # Remove what the PC's own speakers play from the microphone.
    "ignore_speakers": True,
    # Turn the PC's sound down while you talk, in decibels: 6 is a little, 20 is almost silent, 0 leaves it alone.
    "lower_speakers_by": 6,
    # Once a day, ask GitHub for a new version and install it.
    "update_automatically": True,
    # Fix words it keeps mishearing: {"cloud code": "Claude Code"}
    "replacements": {},
}


class Settings(dict):
    def __init__(self):
        super().__init__(copy.deepcopy(DEFAULTS))
        self.first_run = not paths.SETTINGS.exists()
        try:
            self.update(json.loads(paths.SETTINGS.read_text(encoding="utf-8")))
        except FileNotFoundError:
            self.save()
        if self.pop("lower_speakers", True) is False:  # the name of this setting in version 1.0
            self["lower_speakers_by"] = 0

    def save(self):
        paths.SETTINGS.write_text(json.dumps(self, indent=2, ensure_ascii=False), encoding="utf-8")

    def put(self, key, value):
        self[key] = value
        self.save()
