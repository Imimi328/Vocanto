"""Keeps the app up to date from its GitHub releases. Only the small `app` folder is replaced, never the models.

app/RUNTIME is the number of the Python, libraries and models that the installer brings. A release for another number
has no matching update file, so the user is sent to the installer instead.
"""
import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.request
import zipfile

import paths

log = logging.getLogger("updater")
RELEASES = "https://github.com/Imimi328/Vocanto/releases"
LATEST = "https://api.github.com/repos/Imimi328/Vocanto/releases/latest"
APP = paths.ROOT / "app"
WORK = paths.ROOT / "runtime" / "update"
VERSION = (APP / "VERSION").read_text().strip()
FILE = f"vocanto-update-r{(APP / 'RUNTIME').read_text().strip()}.zip"
LARGEST = 20_000_000
FIRST_CHECK, CHECK_EVERY = 60, 24 * 3600  # seconds


def number(version):
    found = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version)
    return tuple(map(int, found.groups())) if found else (0, 0, 0)


def fetch(url, largest=LARGEST):
    request = urllib.request.Request(url, headers={"User-Agent": "Vocanto"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        data = reply.read(largest + 1)
    if len(data) > largest:
        raise ValueError("the download is too big")
    return data


def unpack(data, digest, version):
    """Puts a checked update in WORK/app."""
    if digest != "sha256:" + hashlib.sha256(data).hexdigest():
        raise ValueError("the download is damaged")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if any(not re.fullmatch(r"app/([\w-]+(\.[\w-]+)*/?)*", n) for n in names) or "app/main.pyw" not in names:
            raise ValueError("the update has unexpected files")
        if sum(i.file_size for i in z.infolist()) > 5 * LARGEST or number(z.read("app/VERSION").decode().strip()) != number(version):
            raise ValueError("the update is not what it says it is")
        shutil.rmtree(WORK, ignore_errors=True)
        z.extractall(WORK)


def starts():
    """Can the app in APP load all its parts?"""
    exe = os.path.join(os.path.dirname(sys.executable), "python.exe")
    return subprocess.run([exe, "-E", "-s", str(APP / "main.pyw"), "--self-test"], stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                          creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0


def swap():
    """Puts the new version in place, or the old one back if the new one does not start."""
    old = WORK / "old"
    APP.rename(old)
    try:
        (WORK / "app").rename(APP)
        if starts():
            return
        raise RuntimeError("the new version does not start")
    except BaseException:
        if APP.exists():
            APP.rename(WORK / "broken")
        old.rename(APP)
        raise


class Updater:
    """on_installed(version): restart when convenient. on_news(text): tell the user, with the answer to check_now()."""

    def __init__(self, settings, on_installed, on_news):
        self.settings, self.on_installed, self.on_news = settings, on_installed, on_news
        self.wanted = threading.Event()
        self.installed = None
        self.refused = None  # a version that did not work here
        # In a copy of the Git repository, an update would overwrite the developer's work.
        self.possible = not (paths.ROOT / ".git").exists()
        threading.Thread(target=self._run, daemon=True).start()

    def check_now(self):
        self.wanted.set()

    def _run(self):
        asked = self.wanted.wait(FIRST_CHECK)
        while not self.installed:
            self.wanted.clear()
            if asked or self.settings["update_automatically"]:
                try:
                    self._update(asked)
                except Exception as e:
                    log.warning("no update: %s", e)
                    if asked:
                        self.on_news("Could not check for updates. Try again later.")
            if not self.installed:
                asked = self.wanted.wait(CHECK_EVERY)

    def _update(self, asked):
        release = json.loads(fetch(LATEST))
        version = release["tag_name"].lstrip("v")
        if number(version) <= number(VERSION):
            if asked:
                self.on_news(f"You have the newest version, {VERSION}.")
            return
        if not self.possible:
            if asked:
                self.on_news(f"Version {version} is out. This copy is a Git repository, so update it with Git.")
            return
        asset = next((a for a in release["assets"] if a["name"] == FILE), None)
        if asset is None or version == self.refused:
            if asked:
                self.on_news(f"Version {version} needs the installer: {RELEASES}")
            return
        if not asset["browser_download_url"].startswith("https://github.com/"):
            raise ValueError("unexpected address")
        unpack(fetch(asset["browser_download_url"]), asset.get("digest"), version)
        try:
            swap()
        except Exception:
            self.refused = version
            raise
        log.info("updated from %s to %s", VERSION, version)
        self.installed = version
        self.on_installed(version)


def tidy_up():
    shutil.rmtree(WORK, ignore_errors=True)
