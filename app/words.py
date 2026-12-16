"""The "My words" window: add names and teach the app how you pronounce them."""
import threading

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout,
                               QWidget)

import dictation
from engine import RATE

LISTEN_SECONDS = 6


class WordsWindow(QWidget):
    learned = Signal(str, list, str)

    def __init__(self, settings, engine, icon, save):
        super().__init__()
        self.settings, self.engine, self.save = settings, engine, save
        self.words = {w: list(h) for w, h in settings["words"].items()}
        self.setWindowTitle("My words")
        self.setWindowIcon(icon)
        self.resize(460, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        intro = QLabel("Names and words it should know. If one still comes out wrong, select it, press Teach "
                       "and say it three times.")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        row = QHBoxLayout()
        self.entry = QLineEdit(placeholderText="Add a word, spelled exactly as you want it")
        self.entry.returnPressed.connect(self.add)
        add = QPushButton("Add")
        add.clicked.connect(self.add)
        row.addWidget(self.entry, 1)
        row.addWidget(add)
        layout.addLayout(row)
        self.list = QListWidget()
        self.list.setSpacing(2)
        self.list.currentRowChanged.connect(lambda _: self.refresh_buttons())
        layout.addWidget(self.list, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.teach_button = QPushButton("Teach")
        self.teach_button.clicked.connect(self.teach)
        self.forget_button = QPushButton("Forget pronunciation")
        self.forget_button.clicked.connect(self.forget)
        self.remove_button = QPushButton("Remove")
        self.remove_button.clicked.connect(self.remove)
        row.addWidget(self.teach_button)
        row.addStretch(1)
        row.addWidget(self.forget_button)
        row.addWidget(self.remove_button)
        layout.addLayout(row)
        self.learned.connect(self.on_learned)
        self.listening = False
        self.refresh()

    def refresh(self, select=None):
        select = select or self.current()
        self.list.clear()
        for word, heard in self.words.items():
            item = QListWidgetItem(word + (f"\n    also heard as: {', '.join(heard)}" if heard else ""))
            item.setData(Qt.UserRole, word)
            self.list.addItem(item)
            if word == select:
                self.list.setCurrentItem(item)
        self.refresh_buttons()

    def refresh_buttons(self):
        word = self.current()
        self.teach_button.setEnabled(bool(word) and not self.listening)
        self.forget_button.setEnabled(bool(word and self.words.get(word)))
        self.remove_button.setEnabled(bool(word))

    def current(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def changed(self, select=None):
        self.save({w: list(h) for w, h in self.words.items()})
        self.refresh(select)

    def add(self):
        word = " ".join(self.entry.text().split())
        if word:
            self.words.setdefault(word, [])
            self.entry.clear()
            self.changed(word)

    def remove(self):
        self.words.pop(self.current(), None)
        self.changed()

    def forget(self):
        self.words[self.current()] = []
        self.changed()

    def teach(self):
        word = self.current()
        self.listening = True
        self.refresh_buttons()
        self.status.setText(f"Listening for {LISTEN_SECONDS} seconds. Say “{word}” three times, with a short pause between.")
        threading.Thread(target=self._listen, args=(word,), daemon=True).start()

    def _listen(self, word):
        try:
            blocks, done = [], threading.Event()

            def heard(data, *_):
                blocks.append(data[:, 0].copy())
                if len(blocks) * len(data) >= LISTEN_SECONDS * RATE:
                    done.set()

            stream, = dictation.open_microphone(self.settings["microphone"], heard)
            done.wait(LISTEN_SECONDS + 3)
            stream.stop()
            stream.close()
            self.engine.wake()
            audio = np.concatenate(blocks)
            found = {}
            for part in self.engine.find_speech(audio):
                clip = audio[max(0, part["start"] - RATE // 5):part["end"] + RATE // 5]
                for text in self.engine.heard(clip):
                    found.setdefault(text.lower(), text)
            self.learned.emit(word, list(found.values()), "")
        except Exception as e:
            self.learned.emit(word, [], str(e))

    def on_learned(self, word, found, error):
        self.listening = False
        if error:
            self.status.setText(f"That did not work: {error}")
        elif not found:
            self.status.setText("I did not hear anything. Check the microphone and try again.")
        elif word in self.words:
            known = {h.lower() for h in self.words[word]} | {word.lower()}
            # Anything longer than four words, or tiny, is not this word.
            new = [f for f in found if f.lower() not in known and len(f) > 3 and len(f.split()) <= 4]
            self.words[word] += new
            self.status.setText(f"Learned: {', '.join(new)} → {word}" if new else f"I already hear “{word}” correctly.")
            self.changed(word)
            return
        self.refresh_buttons()
