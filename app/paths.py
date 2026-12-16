"""Folder layout. Importing this first keeps every cache and temp file inside the project folder."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
CACHE = ROOT / "runtime" / "cache"
LOG = ROOT / "vocanto.log"
SETTINGS = ROOT / "settings.json"

for name in ("tmp", "cuda", "hf"):
    (CACHE / name).mkdir(parents=True, exist_ok=True)

os.environ["TEMP"] = os.environ["TMP"] = str(CACHE / "tmp")
os.environ["CUDA_CACHE_PATH"] = str(CACHE / "cuda")
os.environ["HF_HOME"] = str(CACHE / "hf")
os.environ["HF_HUB_OFFLINE"] = "1"  # the speech libraries never go online


def add_cuda_dlls():
    """Make the CUDA libraries in our own runtime folder visible to CTranslate2."""
    cuda = ROOT / "runtime" / "cuda"
    os.add_dll_directory(str(cuda))
    os.environ["PATH"] = f"{cuda};{os.environ['PATH']}"
