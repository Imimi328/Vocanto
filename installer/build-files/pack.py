"""Copies only what the app needs into a new "stage" folder next to this file.

Then: ISCC.exe setup.iss (Inno Setup 7) writes installer/install.exe. Delete "stage" afterwards.
"""
import pathlib, shutil, re
root = pathlib.Path(__file__).resolve().parents[2]; stage = pathlib.Path(__file__).with_name("stage")
site = root / "runtime/venv/Lib/site-packages"; base = next((root / "runtime/python").glob("cpython*none"))
stage.mkdir()  # fails if it exists
def copy(src, dst, skip=()):
    def ignore(folder, names):
        rel = pathlib.Path(folder).relative_to(src).as_posix()
        return [n for n in names if n == "__pycache__" or any(re.fullmatch(p, f"{rel}/{n}".removeprefix("./"), re.I) for p in skip)]
    shutil.copytree(src, dst, ignore=ignore)
copy(base, stage / "runtime/python", ["include", "libs", "tcl", "Scripts", "BUILD", r"DLLs/(tcl|tk|_tkinter|_test|_ctypes_test).*",
     r"Lib/(test|idlelib|tkinter|ensurepip|lib2to3|turtledemo|site-packages|pydoc_data)"])
copy(site, stage / "runtime/python/Lib/site-packages", [r"_virtualenv.*", r"av(-.*|\.libs)?", r"hf_xet(-.*)?", r"numpy/(.*/)?tests"])
av = stage / "runtime/python/Lib/site-packages/av"; av.mkdir()
(av / "__init__.py").write_text('"""Not included: faster-whisper only uses PyAV to read audio files, and this app never does."""\n')
copy(root / "runtime/llama", stage / "runtime/llama")
for name in ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll"):
    shutil.copy2(site / "PySide6" / name, stage / "runtime/python")
for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
    shutil.copy2(site / "PySide6" / name, stage / "runtime/llama")
copy(root / "runtime/cuda", stage / "runtime/cuda"); copy(root / "app", stage / "app")
copy(root / "models/cleanup", stage / "models/cleanup")
for m in ("hinglish", "general"): copy(root / "models" / m, stage / "models" / m)
