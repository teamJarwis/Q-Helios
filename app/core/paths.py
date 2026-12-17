"""Where the app keeps files it writes while running.

On a normal server these go in the project's data/ folder. On Vercel the project
folder is read-only, so they go in /tmp instead (cleared whenever Vercel starts a
fresh copy of the app). Files the app only reads, like data/accuracy.csv, stay in data/.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
ON_VERCEL = bool(os.environ.get("VERCEL"))
STATE_DIR = Path("/tmp/q-helios") if ON_VERCEL else DATA_DIR

if ON_VERCEL:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
