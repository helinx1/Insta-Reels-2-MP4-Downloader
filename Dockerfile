FROM python:3.11-slim

# ffmpeg for MP4 remux/transcode; the converter reads streams via `ffmpeg -i`.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Persistent data + downloads live on volumes (see docker-compose.yml).
ENV DATA_DIR=/data \
    DOWNLOADS_DIR=/data/downloads \
    CACHE_DIR=/data/cache \
    HOST=0.0.0.0 \
    PORT=8000

RUN mkdir -p /data/downloads /data/cache

EXPOSE 8000

# Run as a non-root user.
RUN useradd --create-home --uid 1000 appuser \
 && chown -R appuser:appuser /app /data
USER appuser

CMD ["sh", "-c", "uvicorn backend.main:app --host ${HOST} --port ${PORT} --log-level warning"]