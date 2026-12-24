"""soundcloud download helpers (extracted from downloads.py)."""

import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from aiogram.types import Message

from config import COOKIE_FILE, DOWNLOAD_DIR, MAX_FILE_SIZE, MAX_PLAYLIST_ITEMS, MAX_VIDEO_SIZE, logger
from utils import get_file_size
from ytdlp_helper import run_ytdlp_in_process, build_ytdlp_opts

from downloaders.media import _command_to_opts

async def download_soundcloud_track(
    url: str,
    message: Message,
    *,
    status_message: Message | None = None,
) -> Optional[Path]:
    """Download a single SoundCloud track as MP3."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"sc_track_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = status_message or await message.answer("🎧 Starting SoundCloud track download...")

        output_template = str(temp_dir / "%(title)s.%(ext)s")
        command = [
            "yt-dlp",
            "--format",
            "bestaudio/best",
            "--extract-audio",
            "--audio-format",
            "m4a",
            "--audio-quality",
            "0",
            "--embed-thumbnail",
            "--add-metadata",
            "--output",
            output_template,
            "--no-playlist",
            "--cookies",
            "cookies.txt",
            "--no-warnings",
            "--retry-sleep",
            "1",
            "--force-ipv4",
            "--geo-bypass",
            url,
        ]

        cmd_url, cmd_opts = _command_to_opts(command, url)
        success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)
        logger.info("SoundCloud download success=%s, error=%s", success, error)
        if not success:
            if status_msg:
                await status_msg.edit_text(f"❌ Download failed: {error[:500]}")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        files = list(temp_dir.glob("*.mp3")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm"))
        logger.info("SoundCloud downloaded files in %s: %s", temp_dir, files)
        if not files:
            # Also check for any files to see if yt-dlp downloaded something else
            all_files = list(temp_dir.glob("*"))
            logger.info("All files in temp dir: %s", all_files)
            if status_msg:
                await status_msg.edit_text("❌ No audio file was downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        track_path = files[0]
        if get_file_size(track_path) > MAX_FILE_SIZE:
            if status_msg:
                await status_msg.edit_text(
                    f"❌ File too large ({get_file_size(track_path) // (1024 * 1024)}MB). Maximum is 50MB."
                )
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        if status_msg:
            await status_msg.edit_text("✅ Track downloaded! Sending...")
        return track_path

    except Exception as exc:  # noqa: BLE001
        logger.error("SoundCloud track download error: %s", exc)
        return None


async def download_soundcloud_playlist(
    url: str,
    message: Message,
    *,
    status_message: Message | None = None,
) -> List[Path]:
    """Download SoundCloud playlist as MP3 tracks."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"sc_playlist_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = status_message or await message.answer("📝 Starting SoundCloud playlist download...")

        output_template = str(temp_dir / "%(playlist_index)s - %(title)s.%(ext)s")
        command = [
            "yt-dlp",
            "--format",
            "bestaudio/best",
            "--extract-audio",
            "--audio-format",
            "m4a",
            "--audio-quality",
            "0",
            "--embed-thumbnail",
            "--add-metadata",
            "--output",
            output_template,
            "--yes-playlist",
            "--playlist-end",
            str(MAX_PLAYLIST_ITEMS),
            "--cookies",
            "cookies.txt",
            "--no-warnings",
            "--retry-sleep",
            "1",
            "--force-ipv4",
            "--geo-bypass",
            url,
        ]

        cmd_url, cmd_opts = _command_to_opts(command, url)
        success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)
        if not success:
            if status_msg:
                await status_msg.edit_text(f"❌ Download failed: {error[:500]}")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        files = list(temp_dir.glob("*.mp3")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm"))
        if not files:
            if status_msg:
                await status_msg.edit_text("❌ No audio files were downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        files.sort(key=lambda item: item.name)
        valid_files = [file for file in files if get_file_size(file) <= MAX_FILE_SIZE]

        if not valid_files:
            if status_msg:
                await status_msg.edit_text("❌ All tracks are too large to send")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        if status_msg:
            await status_msg.edit_text(
                f"✅ Downloaded {len(valid_files)} tracks! Sending..."
            )
        return valid_files

    except Exception as exc:  # noqa: BLE001
        logger.error("SoundCloud playlist download error: %s", exc)
        return []
