---
title: Reel → MP4
emoji: 🎬
colorFrom: amber
colorTo: orange
sdk: docker
app_port: 8000
---

# Reel → MP4 / MP3

A local app that turns an Instagram reel or YouTube link into a normal MP4 file,
or just its audio as an MP3.

Python backend (FastAPI + yt-dlp + ffmpeg), plain HTML/CSS/JS frontend. No build
step, no account, no cloud service — it runs on your PC and listens on
`127.0.0.1` only.

## Requirements

- **Python 3.11+** (the launcher prefers `py -3.11`)
- **ffmpeg on PATH** — check with `ffmpeg -version`.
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

1. Copy the link: Instagram **Share → Copy link**, or YouTube **Share → Copy link**
   (watch pages, `youtu.be`, Shorts and live replays all work).
2. Paste it into the box, choose **MP4 video** or **MP3 audio**, and press **Convert**.
3. When it finishes press **Save MP4** / **Save MP3** — the browser downloads it —
   or **Show folder**.

Finished files also sit in `downloads/`. Temporary files live in `.cache/` and are
deleted after each job.

Instagram reels, feed videos and IGTV posts work. Carousels with several videos
produce one file per video. Image-only posts report that there is no video.

YouTube watch pages, `youtu.be` links, Shorts and live replays work. A link that
also carries a playlist still downloads just the one video. YouTube MP4 is capped
at 1080p (the highest anonymous downloads offer); MP3 is 192 kbps.

**Limitations.** YouTube sometimes asks anonymous requests to pass a sign-in
check, especially from a hosted server. Update yt-dlp (`pip install -U yt-dlp`)
first; if the check persists, that video needs a signed-in session and this app
can't fetch it. YouTube cookies can be added in Settings like Instagram's.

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

## Download history

The local app keeps finished downloads in `jobs.db` (SQLite) and shows them in
the history panel, surviving restarts.

The Vercel deployment is stateless, so it stores history in **Vercel KV
(Upstash Redis)** instead: `backend/kvstore.py` keeps the newest 200 records in
one Redis list (`reel:history`), written after each successful download and
read by `GET /api/history`. To enable it, connect the *Upstash for Redis*
integration to the project (Vercel dashboard → Storage); it injects
`KV_REST_API_URL` and `KV_REST_API_TOKEN`. Without those variables history is
simply empty and downloads still work.

## How the MP4 is made

1. yt-dlp fetches the best pairing the site offers (H.264 + AAC where possible,
   merged to MP4; 1080p cap on YouTube). For MP3 it downloads audio only.
2. ffmpeg reads the result with `-i`. If it is already H.264 + AAC, ffmpeg **remuxes**
   with `-c copy` (instant, no quality loss). Otherwise it **transcodes** to
   H.264 (`libx264 -crf 20`) + AAC. For MP3 it extracts the first audio stream
   with `libmp3lame -b:a 192k`.
3. Both MP4 paths write `-movflags +faststart`, so the file starts playing before
   it has fully downloaded and opens in any player.

## Project layout

```
run.py              launcher: picks a port, opens the browser
backend/config.py   paths, saved settings, tool detection
backend/extractor.py  URL validation and normalisation
backend/downloader.py yt-dlp run, progress hooks, friendly errors
backend/converter.py  ffmpeg probe, remux/transcode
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

`/api/download` (the one-request variant used on serverless hosts) is throttled
per client address by default: 10 conversions a minute. `RATE_LIMIT_PER_MINUTE`
overrides that number, and `0` turns the throttle off.

Note: this app shells out to `yt-dlp` and `ffmpeg`, so it cannot run on
Cloudflare Workers / Freebuff Sites — a container-capable host is required.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| *ffmpeg was not found on PATH* | Install ffmpeg, then restart the app. |
| *Instagram wants a logged-in session* | Add cookies (Firefox or `cookies.txt`). |
| *rate-limiting this computer* | Add cookies or wait a few minutes. |
| *YouTube is asking for a sign-in check* | Update yt-dlp, retry, or add cookies for a signed-in session. |
| *MP3 conversion fails* | Make sure ffmpeg is installed and on PATH. |
| Port already in use | Close the other instance; the app tries the next port. |

## Please note

Download only content you have the right to keep. Redistributing someone else's
reel can breach their rights and Instagram's terms of service.
