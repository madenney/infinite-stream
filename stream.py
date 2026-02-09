#!/usr/bin/env python3
"""Infinite Smash Melee Combo Streamer — streams pre-generated combo videos to Twitch 24/7."""

import json
import logging
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
STATE_PATH = BASE_DIR / "state.json"
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi"}
RETRY_DELAY = 5  # seconds to wait after an FFmpeg failure before retrying


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Config ──────────────────────────────────────────────────────────────────


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        log.error("config.json not found. Copy config.example.json to config.json and fill in your Twitch stream key.")
        sys.exit(1)
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    for key in ("twitch_stream_key", "videos_dir", "twitch_ingest"):
        if key not in cfg:
            log.error("config.json missing required key: %s", key)
            sys.exit(1)
    return cfg


# ── State ───────────────────────────────────────────────────────────────────


def default_state() -> dict:
    return {
        "history": [],
        "current": None,
        "stats": {
            "total_videos_played": 0,
            "total_uptime_seconds": 0,
            "last_error": None,
            "stream_started_at": now_iso(),
        },
    }


def load_state() -> dict:
    if STATE_PATH.exists():
        with open(STATE_PATH) as f:
            return json.load(f)
    return default_state()


def save_state(state: dict) -> None:
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=2)


# ── Video discovery ─────────────────────────────────────────────────────────


def discover_videos(videos_dir: Path) -> list[Path]:
    videos = sorted(
        p for p in videos_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
    )
    if not videos:
        log.error("No video files found in %s", videos_dir)
        sys.exit(1)
    log.info("Found %d video(s) in %s", len(videos), videos_dir)
    return videos


def pick_next_video(videos: list[Path], state: dict) -> Path:
    """Return the next video in sequential order, cycling back to the start."""
    if state["current"]:
        last_name = state["current"]["file"]
        names = [v.name for v in videos]
        if last_name in names:
            idx = (names.index(last_name) + 1) % len(videos)
            return videos[idx]
    return videos[0]


# ── FFmpeg streaming ────────────────────────────────────────────────────────


def build_ffmpeg_cmd(video: Path, ingest_url: str, stream_key: str) -> list[str]:
    return [
        "ffmpeg",
        "-re",
        "-i", str(video),
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-b:v", "6000k",
        "-c:a", "aac",
        "-b:a", "160k",
        "-f", "flv",
        f"{ingest_url}/{stream_key}",
    ]


def stream_video(video: Path, config: dict, state: dict) -> bool:
    """Stream a single video. Returns True if it completed normally."""
    cmd = build_ffmpeg_cmd(video, config["twitch_ingest"], config["twitch_stream_key"])
    log.info("Streaming %s", video.name)

    state["current"] = {
        "file": video.name,
        "started_at": now_iso(),
        "status": "streaming",
    }
    save_state(state)

    try:
        proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except FileNotFoundError:
        log.error("ffmpeg not found — is it installed and on PATH?")
        sys.exit(1)

    ended_at = now_iso()

    if proc.returncode == 0:
        log.info("Finished streaming %s", video.name)
        state["current"]["status"] = "completed"
        state["current"]["ended_at"] = ended_at
        state["history"].append(state["current"])
        state["current"] = None
        state["stats"]["total_videos_played"] += 1
        save_state(state)
        return True

    stderr_tail = proc.stderr.decode(errors="replace")[-500:] if proc.stderr else ""
    log.warning("FFmpeg exited with code %d for %s: %s", proc.returncode, video.name, stderr_tail)
    state["current"]["status"] = "errored"
    state["current"]["ended_at"] = ended_at
    state["history"].append(state["current"])
    state["current"] = None
    state["stats"]["last_error"] = f"exit {proc.returncode} at {ended_at}"
    save_state(state)
    return False


# ── Main loop ───────────────────────────────────────────────────────────────


def main() -> None:
    # Graceful shutdown on SIGINT / SIGTERM
    shutting_down = False

    def handle_signal(signum, _frame):
        nonlocal shutting_down
        log.info("Received signal %d, shutting down after current video…", signum)
        shutting_down = True

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    config = load_config()
    state = load_state()

    videos_dir = (BASE_DIR / config["videos_dir"]).resolve()
    if not videos_dir.is_dir():
        log.error("Videos directory does not exist: %s", videos_dir)
        sys.exit(1)

    videos = discover_videos(videos_dir)
    stream_start = time.monotonic()

    log.info("Starting infinite stream loop")

    while not shutting_down:
        video = pick_next_video(videos, state)
        ok = stream_video(video, config, state)

        # Update cumulative uptime
        state["stats"]["total_uptime_seconds"] += int(time.monotonic() - stream_start)
        stream_start = time.monotonic()
        save_state(state)

        if shutting_down:
            break

        # Re-scan in case new videos were added
        videos = discover_videos(videos_dir)

        if not ok:
            log.info("Retrying in %d seconds…", RETRY_DELAY)
            time.sleep(RETRY_DELAY)

    log.info("Stream stopped.")


if __name__ == "__main__":
    main()
