# GIKI Marketplace: production image (Flask app served by Waitress).
FROM python:3.13-slim

# deploy/remote-deploy.sh uses this label to clean up only old versions of this app.
LABEL org.opencontainers.image.title="giki-marketplace"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so this layer is cached until requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Application code (tests, docs and local data are left out by .dockerignore).
COPY run.py .
COPY backend ./backend
COPY frontend ./frontend

# Run as an unprivileged user. /data holds the SQLite database and uploaded photos
# and is meant to be mounted as a volume so it survives container rebuilds.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /data/uploads \
    && chown -R app:app /data
USER app

ENV HOST=0.0.0.0 \
    PORT=8000 \
    GIKI_DB_PATH=/data/giki_marketplace.db \
    GIKI_UPLOAD_DIR=/data/uploads

EXPOSE 8000
VOLUME ["/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)" || exit 1

CMD ["python", "run.py"]
