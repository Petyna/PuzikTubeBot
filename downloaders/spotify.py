"""spotify download helpers (extracted from downloads.py)."""

import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from aiogram.types import Message

from config import COOKIE_FILE, DOWNLOAD_DIR, MAX_FILE_SIZE, MAX_PLAYLIST_ITEMS, MAX_VIDEO_SIZE, logger
from utils import get_file_size
from ytdlp_helper import run_ytdlp_in_process, build_ytdlp_opts
from spotify_resolver import resolve_spotify_track

from downloaders.media import _command_to_opts

def _collect_spotify_audio_files(temp_dir: Path) -> list[Path]:
    """Return flattened list of Spotify audio files inside temp_dir."""
    audio_files = sorted(temp_dir.rglob("*.mp3")) + sorted(temp_dir.rglob("*.m4a")) + sorted(temp_dir.rglob("*.webm"))
    normalized: list[Path] = []

    for audio_path in audio_files:
        target_path = temp_dir / audio_path.name
        if audio_path.parent != temp_dir:
            candidate = target_path
            counter = 1
            while candidate.exists():
                candidate = temp_dir / f"{audio_path.stem}_{counter}{audio_path.suffix}"
                counter += 1
            audio_path.rename(candidate)
            audio_path = candidate
        normalized.append(audio_path)

    return normalized


async def download_spotify_track(url: str, message: Message) -> Optional[Path]:
    """Download a single Spotify resource (track/episode) by searching YouTube."""
    temp_dir: Path | None = None
    status_msg: Message | None = None

    try:
        # Use UUID to avoid temp directory collisions
        download_id = str(uuid.uuid4())[:8]
        temp_dir = DOWNLOAD_DIR / f"spotify_track_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer("🎧 Starting Spotify download...")

        # Resolve Spotify track to YouTube using __NEXT_DATA__
        resolved = await resolve_spotify_track(url)

        if not resolved:
            if status_msg:
                await status_msg.edit_text("❌ Could not resolve Spotify track")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        youtube_url = resolved.get("youtube_url")
        track_name = resolved.get("title")
        artists = resolved.get("artists", [])
        artist = artists[0] if artists else None

        if status_msg:
            if artist:
                await status_msg.edit_text(f"📥 Downloading: {artist} - {track_name}")
            else:
                await status_msg.edit_text(f"📥 Downloading: {track_name}")

        logger.info("Resolved to YouTube: %s", youtube_url)

        if not youtube_url:
            if status_msg:
                await status_msg.edit_text(f"❌ Could not find matching track on YouTube")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        if status_msg:
            await status_msg.edit_text(f"📥 Downloading from YouTube...")

        # Download from YouTube
        output_template = str(temp_dir / "%(title)s.%(ext)s")

        command = [
            "yt-dlp",
            "--format", "bestaudio/best",
            "--extract-audio",
            "--audio-format", "m4a",
            "--audio-quality", "0",
            "--embed-thumbnail",
            "--add-metadata",
            "--output", output_template,
            "--no-warnings",
            "--cookies",
            "cookies.txt",
            youtube_url,
        ]

        cmd_url, cmd_opts = _command_to_opts(command, youtube_url)
        success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)

        if not success:
            # Try without cookies
            if status_msg:
                await status_msg.edit_text("🔄 Retrying without cookies...")
            command_fallback = [
                "yt-dlp",
                "--format", "bestaudio/best",
                "--extract-audio",
                "--audio-format", "m4a",
                "--audio-quality", "0",
                "--embed-thumbnail",
                "--add-metadata",
                "--output", output_template,
                "--no-warnings",
                "--no-check-certificates",
                youtube_url,
            ]
            cmd_url_fallback, opts_fallback = _command_to_opts(command_fallback, youtube_url)
            success, error, _ = await run_ytdlp_in_process(cmd_url_fallback, opts_fallback)

            if not success:
                if status_msg:
                    await status_msg.edit_text(f"❌ Download failed: {error[:500]}")
                shutil.rmtree(temp_dir, ignore_errors=True)
                return None

        files = _collect_spotify_audio_files(temp_dir)
        if not files:
            if status_msg:
                await status_msg.edit_text("❌ No audio file was downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        track_path = files[0]
        file_size = get_file_size(track_path)
        if file_size > MAX_FILE_SIZE:
            if status_msg:
                await status_msg.edit_text(
                    f"❌ File too large ({file_size // (1024 * 1024)}MB). Maximum is 50MB."
                )
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        if status_msg:
            await status_msg.edit_text("✅ Audio downloaded! Sending...")
        return track_path

    except Exception as exc:  # noqa: BLE001
        logger.error("Spotify track download error: %s", exc, exc_info=True)
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        return None


async def download_spotify_playlist(url: str, message: Message) -> List[Path]:
    """Download Spotify playlist/album using __NEXT_DATA__ (no API key required)."""
    from spotify_resolver import resolve_spotify_track, find_best_youtube_match

    temp_dir: Path | None = None
    status_msg: Message | None = None

    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"spotify_playlist_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer("📝 Starting Spotify collection download...")

        # Resolve Spotify playlist using __NEXT_DATA__
        resolved = await resolve_spotify_track(url)

        if not resolved or not resolved.get("tracks"):
            if status_msg:
                await status_msg.edit_text("❌ Could not get Spotify playlist info")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        tracks = resolved.get("tracks", [])
        # Limit to MAX_PLAYLIST_ITEMS
        tracks = tracks[:MAX_PLAYLIST_ITEMS]

        valid_files = []
        for idx, track in enumerate(tracks):
            track_name = track.get("title")
            artists = track.get("artists", [])
            artist = artists[0] if artists else None
            duration_ms = track.get("duration_ms")

            if not track_name:
                continue

            if status_msg:
                if artist:
                    await status_msg.edit_text(f"🔍 [{idx+1}/{len(tracks)}] Searching: {artist} - {track_name}")
                else:
                    await status_msg.edit_text(f"🔍 [{idx+1}/{len(tracks)}] Searching: {track_name}")

            # Search YouTube for the track with scoring
            youtube_url = await find_best_youtube_match(track_name, artists, duration_ms)

            if not youtube_url:
                logger.warning("Could not find YouTube match for: %s - %s", artist, track_name)
                continue

            # Download from YouTube
            output_template = str(temp_dir / f"{idx+1:03d} - %(title)s.%(ext)s")

            command = [
                "yt-dlp",
                "--format", "bestaudio/best",
                "--extract-audio",
                "--audio-format", "m4a",
                "--audio-quality", "0",
                "--embed-thumbnail",
                "--add-metadata",
                "--output", output_template,
                "--no-warnings",
                youtube_url,
            ]

            cmd_url, cmd_opts = _command_to_opts(command, youtube_url)
            success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)

            if not success:
                logger.warning("Failed to download from YouTube: %s", error)
                continue

            # Collect downloaded files
            downloaded_files = list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.mp3")) + list(temp_dir.glob("*.webm"))
            if downloaded_files:
                latest_file = max(downloaded_files, key=lambda p: p.stat().st_mtime)
                file_size = get_file_size(latest_file)
                if file_size <= MAX_FILE_SIZE:
                    valid_files.append(latest_file)

        if not valid_files:
            if status_msg:
                await status_msg.edit_text("❌ No tracks could be downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        if status_msg:
            await status_msg.edit_text(
                f"✅ Downloaded {len(valid_files)} track(s)! Sending..."
            )
        return valid_files

    except Exception as exc:  # noqa: BLE001
        logger.error("Spotify playlist download error: %s", exc, exc_info=True)
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        return []
