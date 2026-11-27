# OSBRONT backend. Python pinned to the exact version Render uses (3.12.7).
# No secrets in this file or the image: every setting comes from the
# environment at run time (.env locally, Render settings in the cloud).
FROM python:3.12.7-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

WORKDIR /app

# Unprivileged user that runs the app.
RUN groupadd --system app && useradd --system --gid app --no-create-home --shell /usr/sbin/nologin app

# Dependencies first so this layer is cached until requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Code is owned by root and read-only to the app user.
COPY app ./app
COPY migrations ./migrations
COPY tests ./tests
COPY alembic.ini start.sh ./
RUN chmod 0555 start.sh \
    && mkdir -p /app/uploads \
    && chown app:app /app/uploads

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=4)"]

CMD ["./start.sh"]
