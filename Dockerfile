# Q-Helios API + the built page, for a server (Delta's or any Linux machine with Docker).
# Not tested on this PC (Docker isn't installed here). Secrets come from the environment (.env.local on the
# server, or the platform's secret store), never from this image.
FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/q-helios

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY scripts ./scripts
COPY frontend ./frontend
# Results the app reads at runtime (accuracy.csv feeds /accuracy and the front page; the others are small
# copies of what the loaders wrote). The big demo snapshot (data/*.json) stays out: see .dockerignore.
COPY data/*.csv ./data/

# run as a normal user, not root; data/ and logs/ are the only places it writes
RUN useradd --create-home qh && mkdir -p data logs && chown -R qh data logs
USER qh

# Hosts like Railway say which port to listen on in $PORT; 8000 everywhere else.
ENV PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=4)"
# One worker: the answer cache, the pre-warmer and the survey's rate limit live in this process's memory.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
