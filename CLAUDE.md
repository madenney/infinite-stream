# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Infinite Smash Melee Combo Streamer — a Python program that streams pre-generated Super Smash Bros Melee combo videos to Twitch 24/7 via FFmpeg.

## Run

```bash
python stream.py
```

Requires `ffmpeg` on PATH and a valid `config.json` (copy from `config.example.json`).

## Architecture

- **`stream.py`** — Single-file entry point. Loads config, scans `videos/` for `.mp4`/`.mkv`/`.avi` files, and streams them sequentially in an infinite loop via FFmpeg → RTMP.
- **`config.json`** — User config (gitignored). Contains Twitch stream key, videos directory, and ingest URL.
- **`state.json`** — Auto-managed runtime state (gitignored). Tracks play history, current video, and cumulative stats.

## Conventions

- Pure Python stdlib only — no pip dependencies.
- Videos are placed in `videos/` and are gitignored.
