---
title: Reel → MP4
emoji: 🎬
colorFrom: amber
colorTo: orange
sdk: docker
app_port: 8000
---

# Reel → MP4

A local app that turns an Instagram reel link into a normal MP4 file you can keep.

Python backend (FastAPI + yt-dlp + ffmpeg), plain HTML/CSS/JS frontend. No build
step, no account, no cloud service — it runs on your PC and listens on
`127.0.0.1` only.

## Requirements

- **Python 3.11+** (the launcher prefers `py -3.11`)
- **ffmpeg and ffprobe on PATH** — check with `ffmpeg -version`.
  Install on Windows: `winget install Gyan.FFmpeg`

## Run it

Double-click **`start.bat`**. It creates `.venv`, installs dependencies and opens
the app in your browser.

Or manually:

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python run.py
```

The app chooses the first free port in `8777–8781` and prints the URL.

## Use it

1. In Instagram, open the reel → **Share** → **Copy link**.
2. Paste it into the box and press **Get MP4**.
3. When it finishes press **Save MP4** — the browser downloads it — or **Show folder**.

Finished files also sit in `downloads/`. Temporary files live in `.cache/` and are
deleted after each job.

Reels, feed videos and IGTV posts work. Carousels with several videos produce one
MP4 per video. Image-only posts report that there is no video.

## Why you may need cookies

Instagram now gates a lot of content behind a login and rate-limits anonymous
requests. When a download fails with *"Instagram wants a logged-in session"*,
open **Settings & cookies** and either:

- pick **Firefox** as the cookie source (most reliable on Windows — recent Chrome
  and Edge builds encrypt their cookie store, so `--cookies-from-browser chrome`
  often fails), or
- paste the contents of a `cookies.txt` file in Netscape format. Export one with a
  browser extension such as *Get cookies.txt LOCALLY*.

Cookies are stored in `cookies.txt` in this folder and are never sent anywhere
except to Instagram, by yt-dlp. Delete them with the button in Settings.

The **Impersonate a browser fingerprint** option (via `curl_cffi`) raises the
success rate for anonymous requests; it is retried automatically without
impersonation if that is what breaks a download.

## How the MP4 is made

1. yt-dlp fetches the best video+audio pairing Instagram offers
   (`bv*[ext=mp4]+ba[ext=m4a]`, merged to MP4).
2. ffprobe inspects the result. If it is already H.264 + AAC, ffmpeg **remuxes**
   with `-c copy` (instant, no quality loss). Otherwise it **transcodes** to
   H.264 (`libx264 -crf 20`) + AAC.
3. Both paths write `-movflags +faststart`, so the MP4 starts playing before it
   has fully downloaded and opens in any player.

## Project layout

```
run.py              launcher: picks a port, opens the browser
backend/config.py   paths, saved settings, tool detection
backend/extractor.py  URL validation and normalisation
backend/downloader.py yt-dlp run, progress hooks, friendly errors
backend/converter.py  ffprobe check, ffmpeg remux/transcode
backend/jobs.py     job table, worker pool, output naming
backend/main.py     FastAPI routes and static frontend
frontend/           index.html, styles.css, app.js
```

Jobs are held in memory, so the list is cleared when the server stops.

## Hosting on a VPS (Docker)

```bash
docker compose up -d --build
```

Finished files and job history live in the `reel2mp4_data` volume. To harden the
public deployment, set `API_KEY` and `RATE_LIMIT_PER_MINUTE` in `docker-compose.yml`
(or a `.env` file) — see `.env.example`. When `API_KEY` is set, every `/api/*`
request must carry `X-API-Key: <value>`; the frontend prompts for it on first use.

Note: this app shells out to `yt-dlp` and `ffmpeg`, so it cannot run on
Cloudflare Workers / Freebuff Sites — a container-capable host is required.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| *ffmpeg was not found on PATH* | Install ffmpeg, then restart the app. |
| *Instagram wants a logged-in session* | Add cookies (Firefox or `cookies.txt`). |
| *rate-limiting this computer* | Add cookies or wait a few minutes. |
| Port already in use | Close the other instance; the app tries the next port. |

## Please note

Download only content you have the right to keep. Redistributing someone else's
reel can breach their rights and Instagram's terms of service.
