#!/bin/bash

set -e
cd "$(dirname "$0")/.."

ask() {   # ask "question" -> true only on y/yes
    read -r -p "$1 [y/N] " answer
    [[ "$answer" =~ ^[Yy]([Ee][Ss])?$ ]]
}

echo "== 1. Python"
if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 isn't installed. Get Python 3.12 or newer from https://www.python.org/downloads/macos/ and run this again."
    exit 1
fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    echo "Found $(python3 --version); Q-Helios needs 3.12 or newer."
    exit 1
fi
echo "OK: $(python3 --version)"

echo "== 2. Project Python folder (.venv)"
if [ -x .venv/bin/python ]; then
    echo "OK: .venv already exists"
else
    python3 -m venv .venv
    echo "Made .venv"
fi
PY=.venv/bin/python

echo "== 3. Libraries"
if "$PY" -m pip show xgboost >/dev/null 2>&1 && \
   "$PY" -c 'import fastapi, sqlalchemy, psycopg, numpy, scipy, alembic, uvicorn, pytest' 2>/dev/null; then
    echo "OK: libraries already installed"
elif ask "Download and install the libraries in requirements.txt into .venv (a few hundred MB)?"; then
    "$PY" -m pip install -r requirements.txt
else
    echo "Skipped. Run this script again when you're ready."
    exit 0
fi

echo "== 4. XGBoost"
if "$PY" -c 'import xgboost' 2>/dev/null; then
    echo "OK: XGBoost loads"
else
    echo "XGBoost doesn't load. On a Mac it usually needs the libomp library from Homebrew."
    if command -v brew >/dev/null 2>&1; then
        if ask "Install libomp with Homebrew (a few MB)?"; then
            brew install libomp
            "$PY" -c 'import xgboost' && echo "OK: XGBoost loads now"
        fi
    else
        echo "Homebrew isn't installed (https://brew.sh). Without XGBoost the position model and risk model won't run."
    fi
fi

echo "== 5. Settings file (.env.local)"
if [ -f .env.local ]; then
    echo "OK: .env.local exists"
else
    cp .env.example .env.local
    echo "Made .env.local from .env.example."
    echo "Open it, paste DATABASE_URL and DATABASE_URL_UNPOOLED from the Neon Console, save, and run this script again."
    exit 0
fi

echo "== 6. Database"
"$PY" -m app.database.connection

echo
echo "All set. Start the app with:"
echo "    source .venv/bin/activate"
echo "    uvicorn app.main:app --reload"
echo "then open http://127.0.0.1:8000/app/"
