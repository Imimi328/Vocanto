"""Recognises the user's own words, even when the speech model wrote something that only sounds like them."""
import json
import re
from functools import lru_cache

import paths

VOWELS = set("aeiou")
NEAR = [set("td"), set("pb"), set("kg"), set("sj"), set("vb"), set("nm"), set("vf")]
# An Indian r is a quick tap of the tongue, which the models often write as d or l.
TAPPED = [set("rd"), set("rl")]
# Real words that sound just like somebody's name for something. Teaching the word overrides this.
EVERYDAY = {"emoji", "emojis"}
LITTLE = set("a i or on of is in to and the at as it be he we ka ki ke ko se hai".split())
HINDI = set("kar kaar aur har ghar par bhar phir mera tera tha thi the raha rahi rahe hoon ho na nahi ek do kya kuch".split())
TOKEN = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")


@lru_cache(4096)
def sound(text):
    """Rough pronunciation: 'Git Hub' and 'GitHub' come out alike."""
    s = re.sub(r"[^a-z]", "", text.lower())
    s = re.sub(r"^h(?=[aeiou])", "", s)  # "Ed" is often heard as "Head"
    for pattern, to in (("ph", "f"), ("ck", "k"), ("tch", "ch"), (r"c(?=[eiy])", "s"), ("c(?!h)", "k"), ("q", "k"),
                        ("x", "ks"), ("z", "s"), (r"g(?=[eiy])", "j"), ("w", "v"), ("y", "i"),
                        (r"(?<=[b-df-hj-np-tv-z])h", ""), (r"(.)\1+", r"\1")):
        s = re.sub(pattern, to, s)
    return s


def _swap(a, b):
    if a == b:
        return 0
    if a in VOWELS and b in VOWELS:
        return 0.35
    if any(a in n and b in n for n in TAPPED):
        return 0.4
    return 0.6 if any(a in n and b in n for n in NEAR) else 1


def likeness(a, b):
    """1 = sounds the same. Vowels count less, because that is where accents differ."""
    a, b = sound(a), sound(b)
    if not a or not b:
        return 0
    gap = lambda c: 0.45 if c in VOWELS else 1
    row = [0]
    for c in b:
        row.append(row[-1] + gap(c))
    for x in a:
        new = [row[0] + gap(x)]
        for j, y in enumerate(b, 1):
            new.append(min(row[j] + gap(x), new[-1] + gap(y), row[j - 1] + _swap(x, y)))
        row = new
    return 1 - row[-1] / max(len(a), len(b))


@lru_cache(1)
def ordinary_words():
    """Everyday English words, taken from the speech model's own dictionary, plus short Hindi ones."""
    tokens = json.loads((paths.MODELS / "general" / "tokenizer.json").read_text(encoding="utf-8"))["model"]["vocab"]
    return {t[1:].lower() for t in tokens if re.fullmatch("\u0120[A-Za-z]{2,}", t)} | LITTLE | HINDI


class Vocabulary:
    """words: {"Verilo": ["very low", ...]}. The list holds what the model heard when the word was taught."""

    def __init__(self, words):
        self.set(words)

    def set(self, words):
        self.words = words
        self.hint = ", ".join(words) or None

    def _match(self, phrase):
        if phrase.replace(" ", "") in self.words:
            return None
        best, best_score = None, 0
        for word, heard in self.words.items():
            if phrase.lower() in (h.lower() for h in heard):
                return word
            a, b = sound(phrase)[:1], sound(word)[:1]
            if len(word) < 5 or (a != b and not {a, b} <= VOWELS):
                continue
            score = likeness(phrase, word)
            if score > best_score:
                best, best_score = word, score
        parts = phrase.lower().split()
        if EVERYDAY & set(parts):
            return None
        # "work kar raha hoon", "worker" and "work or study" are ordinary speech, so they need a near-perfect match.
        if parts[-1] in LITTLE:
            needed = 0.98 if len(parts) > 1 else 2
        elif all(w in ordinary_words() for w in parts):
            needed = 0.93
        else:
            needed = 0.84
        return best if best_score >= needed else None

    def apply(self, text):
        if not self.words:
            return text
        tokens = list(TOKEN.finditer(text))
        out, pos, i = [], 0, 0
        while i < len(tokens):
            for n in (4, 3, 2, 1):
                group = tokens[i:i + n]
                between = [text[a.end():b.start()] for a, b in zip(group, group[1:])]
                if len(group) < n or any(b not in (" ", "-") for b in between):
                    continue
                word = self._match(" ".join(t.group() for t in group))
                if word:
                    out += [text[pos:group[0].start()], word]
                    pos, i = group[-1].end(), i + n
                    break
            else:
                i += 1
        return "".join(out) + text[pos:]

    def plausible(self, text, rough):
        """False if `text` has one of the user's words where `rough`, written without the hint, has nothing like it."""
        tokens = list(TOKEN.finditer(rough))
        spans = [rough[a.start():b.end()] for i, a in enumerate(tokens) for b in tokens[i:i + 4]]
        return all(text.count(word) <= sum(likeness(s, word) >= 0.5 for s in spans) for word in self.words if word in text)

    def confirm(self, text, second):
        """`second` comes from the model that knows the words but is weak at Hindi. Where it heard one of them,
        look for something in `text` that sounds roughly like it. Both must agree, so this can be lenient."""
        for word in self.words:
            for _ in range(second.count(word) - text.count(word)):
                tokens = [t for t in TOKEN.finditer(text) if t.group() not in self.words]
                spans = [(a.start(), b.end()) for i, a in enumerate(tokens) for b in tokens[i:i + 3]]
                best = max(spans, key=lambda s: (likeness(text[s[0]:s[1]], word), s[0] - s[1]), default=None)
                if not best or likeness(text[best[0]:best[1]], word) < 0.72:
                    break
                text = text[:best[0]] + word + text[best[1]:]
        return text

    def restore(self, before, after):
        """Puts back any of the user's words that the cleanup model "corrected"."""
        after = self.apply(after)
        for word in self.words:
            if word in before and word not in after:
                close = [t for t in TOKEN.finditer(after) if likeness(t.group(), word) >= 0.75]
                for t in reversed(close[:before.count(word)]):
                    after = after[:t.start()] + word + after[t.end():]
        return after
