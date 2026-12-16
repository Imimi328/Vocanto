"""Tests for the parts that decide what gets written. Run from the project folder:

    runtime\\venv\\Scripts\\python.exe -m unittest discover tests
"""
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import updater  # noqa: E402
from hinglish import natural  # noqa: E402
from polish import faithful, one_line  # noqa: E402
from vocab import Vocabulary  # noqa: E402


class Cleanup(unittest.TestCase):
    def test_grammar_fixes_are_kept(self):
        for said, fixed in (("She is working here since five years.", "She has been working here for five years."),
                            ("He forget it.", "He forgot it."),
                            ("Meeting is on Monday. No wait, Tuesday.", "The meeting is on Tuesday.")):
            self.assertTrue(faithful(said, fixed), said)

    def test_answers_and_translations_are_refused(self):
        for said, wrong in (("What is the capital of France?", "Paris."),
                            ("Tell me a joke.", "Why did the chicken cross the road?"),
                            ("Kal main office gaya tha.", "I went to the office yesterday."),
                            ("Mera kaam ho gaya hai.", "My work is done.")):
            self.assertFalse(faithful(said, wrong), said)

    def test_lists_never_press_enter(self):
        self.assertNotIn("\n", one_line("Buy:\n\n- milk\n- eggs"))


class Hinglish(unittest.TestCase):
    def test_natural_spelling(self):
        self.assertEqual(natural("yah chaahie"), "ye chahiye")


@unittest.skipUnless((ROOT / "models/general/tokenizer.json").exists(), "needs the models")
class OwnWords(unittest.TestCase):
    words = Vocabulary({"Verilo": ["very low"], "Thornica": []})

    def test_taught_mishearing(self):
        self.assertEqual(self.words.apply("Open very low now."), "Open Verilo now.")

    def test_ordinary_speech_is_left_alone(self):
        for text in ("Very slowly, please.", "Main kal aaunga.", "The thorn is sharp."):
            self.assertEqual(self.words.apply(text), text)

    def test_words_nobody_said_are_not_plausible(self):
        self.assertFalse(self.words.plausible("Verilo, Thornica.", "oh wow"))
        self.assertTrue(self.words.plausible("Open Verilo.", "open verylo"))


class Updates(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        updater.WORK = Path(self.folder.name) / "update"

    def package(self, version="9.0.0", **extra):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name, text in {"app/main.pyw": "", "app/VERSION": version, **extra}.items():
                z.writestr(name, text)
        return out.getvalue(), "sha256:" + hashlib.sha256(out.getvalue()).hexdigest()

    def test_versions(self):
        self.assertGreater(updater.number("v1.10.0"), updater.number("1.9.9"))
        self.assertEqual(updater.number("nightly"), (0, 0, 0))

    def test_good_package(self):
        data, digest = self.package()
        updater.unpack(data, digest, "9.0.0")
        self.assertTrue((updater.WORK / "app" / "main.pyw").exists())

    def test_bad_packages_are_refused(self):
        data, digest = self.package()
        cases = [(data + b"x", digest, "9.0.0"), (data, None, "9.0.0"), (data, digest, "9.1.0"),
                 (*self.package(**{"app/../../evil.py": ""}), "9.0.0"), (*self.package(**{"runtime/x.dll": ""}), "9.0.0"),
                 (*self.package(**{"app/..": ""}), "9.0.0"), (*self.package(**{"C:/evil.py": ""}), "9.0.0")]
        for case in cases:
            with self.assertRaises(ValueError):
                updater.unpack(*case)
            self.assertFalse(updater.WORK.exists())


if __name__ == "__main__":
    unittest.main()
