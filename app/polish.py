"""Cleans up the whole message with a tiny language model. Runs on the processor, so it takes no GPU memory."""
import ctypes
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import threading
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

import paths

log = logging.getLogger("polish")
PROMPT = (Path(__file__).parent / "cleanup-prompt.txt").read_text(encoding="utf-8")
MODEL = paths.MODELS / "cleanup" / "utter-dictation-cleanup-qwen-q6_k.gguf"
SERVER = paths.ROOT / "runtime" / "llama" / "llama-server.exe"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))

LITTLE = set("""a an the this that these those i me my you your he him his she her it its we us our they them their is am are
was were be been being do does did done have has had having go goes went gone will would can could shall should may might must
not no to of in on at by for from with into about as if or and but so than then there here what which who when where why how
since until while because some any much many more most doesn didn don isn aren wasn weren hasn haven hadn won couldn wouldn
shouldn t s re ve ll d m""".split())


def _end_with_us(process):
    """Ties the model server to this app, so it can never be left running on its own."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k.CreateJobObjectW(None, None)
    info = (ctypes.c_byte * 144)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000  # LimitFlags = KILL_ON_JOB_CLOSE
    if not (k.SetInformationJobObject(job, 9, info, 144) and k.AssignProcessToJobObject(job, int(process._handle))):
        log.warning("could not tie the cleanup model to the app: %s", ctypes.get_last_error())
    return job


class Polisher:
    def __init__(self, idle_minutes):
        self.key = secrets.token_hex(16)
        self.process = None
        self.lock = threading.Lock()
        self.idle_seconds = int(idle_minutes * 60) or -1

    def _start(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.process = subprocess.Popen(
            [str(SERVER), "-m", str(MODEL), "--host", "127.0.0.1", "--port", str(self.port), "--api-key", self.key,
             "--offline", "--no-webui", "-c", "4096", "-np", "1", "-ngl", "0", "-t", str(max(2, min(6, (os.cpu_count() or 8) // 2))), "--jinja",
             "--chat-template-kwargs", '{"enable_thinking":false}', "--sleep-idle-seconds", str(self.idle_seconds),
             "--spec-type", "ngram-simple", "--spec-ngram-simple-size-n", "3", "--spec-ngram-simple-size-m", "16"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            # Its threads work in step, so on a busy PC one waiting thread would hold up all of them.
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.ABOVE_NORMAL_PRIORITY_CLASS)
        self.job = _end_with_us(self.process)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and self.process.poll() is None:
            try:
                HTTP.open(f"http://127.0.0.1:{self.port}/health", timeout=2).close()
                return
            except OSError:
                time.sleep(0.2)
        raise RuntimeError("the cleanup model did not start")

    def warm_up(self):
        """Load everything in the background, so that the first real message is quick."""
        def go():
            try:
                self._ask("Hello.")
            except Exception:
                log.exception("cleanup model unavailable")
        threading.Thread(target=go, daemon=True).start()

    def _ask(self, text):
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                self._start()
            body = {"messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
                    "temperature": 0, "max_tokens": len(text) // 2 + 24, "cache_prompt": True}
            request = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/v1/chat/completions", json.dumps(body).encode(),
                {"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
            with HTTP.open(request, timeout=15) as reply:
                answer = json.load(reply)["choices"][0]
            # Cut off at the limit means it got stuck repeating itself.
            return answer["message"]["content"] if answer["finish_reason"] == "stop" else text

    def polish(self, text):
        """The cleaned message, the same text if the model strays from what was said, or None if it did not answer."""
        try:
            better = one_line(self._ask(text))
        except Exception:
            log.exception("cleanup failed")
            return None
        return better if faithful(text, better) else text


def one_line(text):
    """Lists become running text: pressing Enter would send the message in most chat apps."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    out = ""
    for line in lines:
        bullet = line.startswith(("- ", "* "))
        line = line[2:] if bullet else line
        out += (", " if bullet and out and out[-1] not in ".!?:," else " " if out else "") + line
    return out


def faithful(before, after):
    """A cleanup may drop fillers and corrected words, but must not answer, translate or invent."""
    a, b = (re.findall(r"\w+", t.lower()) for t in (before, after))
    if not b or len(b) > 1.25 * len(a) + 3 or len(b) < 0.35 * len(a):
        return False
    known = set(a)
    if sum(w in known for w in b) / len(b) >= (0.5 if len(b) < 6 else 0.7):
        return True
    # Translated Hinglish loses the words that were said.
    said = [w for w in a if w not in LITTLE]
    if sum(any(alike(w, k) for k in b) for w in said) < 0.6 * len(said):
        return False
    # Grammar fixes add little words ("has been", "for") and change endings ("forget", "forgot"). Those are fine.
    new = [w for w in b if w not in LITTLE and not any(alike(w, k) for k in a)]
    return len(new) <= max(1, 0.2 * len(b)) and len(new) < len(b)


def alike(a, b):
    same = 0
    while same < min(len(a), len(b)) and a[same] == b[same]:
        same += 1
    return a == b or (same >= 3 and same >= 0.5 * max(len(a), len(b))) or (a[:1] == b[:1] and a[-1:] == b[-1:] and len(a) == len(b) > 2)
