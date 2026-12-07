FROM node:24-bookworm-slim AS test-node

FROM python:3.14-slim AS base

WORKDIR /app
COPY backend/requirements.lock backend/
RUN pip install --no-cache-dir -r backend/requirements.lock

FROM base AS checks
COPY --from=test-node /usr/local/bin/node /usr/local/bin/node
COPY backend/requirements.txt backend/requirements-dev.txt backend/requirements-rag.txt backend/
RUN pip install --no-cache-dir -r backend/requirements-dev.txt
COPY Dockerfile ./
COPY backend/ backend/
COPY frontend/ frontend/
COPY deploy/n8n-tutor.json deploy/
RUN node --test frontend/tools/*.test.mjs && node frontend/tools/i18n-coverage.mjs
WORKDIR /app/backend
RUN python -m pytest -n 4 --dist worksteal -q -p no:cacheprovider

FROM base AS runtime

# Immutable CC0 Thorsten voice; verify both downloads before using them.
RUN python - <<'PY'
import hashlib, pathlib, urllib.request
root = pathlib.Path('/opt/satz-tts')
root.mkdir()
base = 'https://huggingface.co/rhasspy/piper-voices/resolve/03b8afc6a42ab34599a268d00c874e0024f4345c/de/de_DE/thorsten/medium/'
for name, sha in [('de_DE-thorsten-medium.onnx', 'fd270eb3d1ebf91d763f8a0f949b1b1bebdfefaea18c3aaf8577dd34536e064f'), ('de_DE-thorsten-medium.onnx.json', 'e5bb7410dcbbcc0be6f4544f6bc66612b315ab5cb3099ec44bb46d860bc7cca9')]:
    data = urllib.request.urlopen(base + name, timeout=120).read()
    if hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError('Voice checksum mismatch: ' + name)
    path = root / name
    path.write_bytes(data)
    path.chmod(0o444)
root.chmod(0o555)
PY
ENV SATZ_TTS_VOICE=/opt/satz-tts/de_DE-thorsten-medium.onnx
ENV SATZ_TTS_CACHE=/var/lib/syntax-stack/tts

COPY backend/app backend/app
COPY backend/content/grammar backend/content/grammar
COPY backend/content/levels backend/content/levels
COPY backend/content/templates_de backend/content/templates_de
COPY backend/content/lexicon backend/content/lexicon
COPY backend/content/mistakes_de.yaml backend/content/
# grammar-point catalogue: read by the bank generator and by app.grammar at import time
COPY backend/content/grammar_points.yaml backend/content/
# mistake notes and short labels: used by the live-classroom dashboard at runtime
COPY backend/content/mistake_labels.yaml backend/content/
# generated nicknames and the free-name blocklist: loaded at import time
COPY backend/content/nickname_words.yaml backend/content/name_blocklist.yaml backend/content/
# Misaki's coaching lines (PvP training mode): loaded at import time
COPY backend/content/misaki_coach.yaml backend/content/
COPY backend/content/misaki_library.json backend/content/misaki_notes.json backend/content/
COPY backend/content/misaki_playbook.yaml backend/content/verified_drills.yaml backend/content/stories_de.yaml backend/content/
COPY backend/scripts/generate_bank_de.py backend/scripts/
COPY backend/scripts/index_misaki_library.py backend/scripts/
COPY backend/scripts/reinforce_flywheel.py backend/scripts/reinforce_evolve.py backend/scripts/
RUN python backend/scripts/generate_bank_de.py
COPY frontend/index.html frontend/index.html
COPY frontend/*.png frontend/favicon.ico frontend/favicon.svg frontend/manifest.json frontend/robots.txt frontend/sitemap.xml frontend/
COPY frontend/css frontend/css
COPY frontend/js frontend/js
COPY frontend/vendor frontend/vendor

# Player databases keep their existing volume and environment path across redeploys.
# The legacy variable locates the data directory; no retired sets are read or modified.
RUN mkdir -p /var/lib/syntax-stack && chown 10001 /var/lib/syntax-stack backend/data
ENV SYNTAX_STACK_CUSTOM_DB=/var/lib/syntax-stack/custom.sqlite
ENV SYNTAX_STACK_REINFORCE_DB=/var/lib/syntax-stack/reinforce.sqlite

ENV PYTHONDONTWRITEBYTECODE=1
USER 10001

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/api/health', timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8001"]
