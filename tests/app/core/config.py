import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR / ".env.local", override=True)

DATABASE_URL = os.getenv("DATABASE_URL")

DATABASE_URL_UNPOOLED = os.getenv("DATABASE_URL_UNPOOLED")

if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. Create .env.local in the q-helios-backend folder: "
        "run `neon env pull`, or copy .env.example and paste the connection strings "
        "from the Neon Console (see README.md, step 3)."
    )
