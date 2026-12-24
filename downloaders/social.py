"""social download helpers (extracted from downloads.py)."""

import asyncio
import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from aiogram.types import Message

from config import COOKIE_FILE, DOWNLOAD_DIR, MAX_FILE_SIZE, MAX_PLAYLIST_ITEMS, MAX_VIDEO_SIZE, logger
from utils import get_file_size
from ytdlp_helper import run_ytdlp_in_process, build_ytdlp_opts

from downloaders.media import _build_format_selectors, _command_to_opts, compress_video

async def run_gallery_dl(url: str, output_dir: Path) -> tuple[bool, str]:
    """Run gallery-dl command with multiple cookie strategies."""
    
    # Try different cookie strategies
    strategies = [
        {"name": "no_cookies", "args": []},
    ]
    
    last_output = ""
    
    for strat in strategies:
        cmd = [
            "gallery-dl",
            "--dest", str(output_dir),
            "--directory", "",
            "--filename", "{num:>03}_{post_shortcode}.{extension}",
            "--no-part",
        ]
        
        # Add strategy-specific args
        if strat["args"]:
            cmd.extend(strat["args"])
        
        cmd.append(url)
        
        try:
            logger.info("Trying gallery-dl with strategy: %s", strat["name"])
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, stderr = await process.communicate()
            
            output = stdout.decode() + stderr.decode()
            last_output = output
            success = process.returncode == 0
            
            logger.info("gallery-dl (%s) return code: %d", strat["name"], process.returncode)
            if stdout:
                logger.info("gallery-dl STDOUT: %s", stdout.decode())
            if stderr:
                logger.info("gallery-dl STDERR: %s", stderr.decode())
            
            if success:
                return True, output
                
            # If failed, try next strategy
            await asyncio.sleep(0.5)
            
        except Exception as exc:
            logger.error("gallery-dl execution failed: %s", exc)
            last_output = str(exc)
            
    return False, last_output


async def download_social_media_media(
    url: str,
    message: Message,
    *,
    folder_prefix: str,
    start_message: str,
    sleep_interval: float | None = None,
    extra_args: list[str] | None = None,
    strip_query: bool = True,
) -> List[Path]:
    video_extensions = {".mp4", ".m4v", ".mov", ".webm", ".mkv"}
    photo_extensions = {".jpg", ".jpeg", ".png", ".webp"}
    supported_extensions = video_extensions | photo_extensions | {".gif"}

    try:
        target_url = url.split("?")[0] if strip_query else url
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"{folder_prefix}_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer(start_message)

        output_template = str(temp_dir / "%(playlist_index)03d - %(title)s.%(ext)s")
        format_selector, fallback_selector = _build_format_selectors(1080, enforce_avc=False)

        def build_command(format_string: str, include_cookies: bool) -> list[str]:
            command = [
                "yt-dlp",
                "--format",
                format_string,
                "--merge-output-format",
                "mp4",
                "--output",
                output_template,
                "--yes-playlist",
                "--max-filesize",
                f"{MAX_VIDEO_SIZE}",
                "--no-check-certificates",
                "--user-agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "--add-header",
                "Accept-Language:en-US,en;q=0.9",
                "--extractor-retries",
                "3",
                "--fragment-retries",
                "3",
                "--retry-sleep",
                "1",
                "--ignore-errors",
                "--no-warnings",
                target_url,
            ]

            if include_cookies:
                command.extend([
                    "--cookies",
                    "cookies.txt",
                ])

            if sleep_interval:
                command.extend([
                    "--sleep-interval",
                    str(sleep_interval),
                ])

            if extra_args:
                command.extend(extra_args)

            return command

        attempts: list[tuple[str, str, bool]] = [
            ("primary", format_selector, True),
            ("primary_no_cookies", format_selector, False),
            ("fallback", fallback_selector, True),
            ("fallback_no_cookies", fallback_selector, False),
        ]

        success = False
        output = ""
        current_message_text = start_message  # Track current message content

        for label, selector, include_cookies in attempts:
            if label.startswith("fallback") and not success:
                new_message = "🔄 Trying alternative download method..."
                if new_message != current_message_text:
                    await status_msg.edit_text(new_message)
                    current_message_text = new_message
            elif label.endswith("no_cookies"):
                new_message = "🔄 Retrying without cookies..."
                if new_message != current_message_text:
                    await status_msg.edit_text(new_message)
                    current_message_text = new_message

            cmd_url, cmd_opts = _command_to_opts(build_command(selector, include_cookies), target_url)
            success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)
            if success:
                break

        files = sorted(
            path
            for path in temp_dir.iterdir()
            if path.is_file() and path.suffix.lower() in supported_extensions
        )
        
        # Debug: Log what files are found
        all_files = list(temp_dir.iterdir())
        logger.info(f"Temp dir contents: {[p.name for p in all_files if p.is_file()]}")
        logger.info(f"Supported extensions: {supported_extensions}")
        logger.info(f"Files with supported extensions: {[p.name for p in files]}")
        
        if not files:
            await status_msg.edit_text("❌ No media files were downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        processed_files: List[Path] = []
        for media_path in files:
            suffix = media_path.suffix.lower()
            if suffix in video_extensions:
                file_size = get_file_size(media_path)
                if file_size > MAX_VIDEO_SIZE:
                    new_message = f"⚙️ Compressing {media_path.stem} to fit Telegram limits..."
                    if new_message != current_message_text:
                        await status_msg.edit_text(new_message)
                        current_message_text = new_message
                    compressed = await compress_video(media_path, MAX_VIDEO_SIZE)
                    if not compressed:
                        await status_msg.edit_text(
                            f"❌ {media_path.stem} is too large even after compression."
                        )
                        shutil.rmtree(temp_dir, ignore_errors=True)
                        return []
                    media_path = compressed

            processed_files.append(media_path)

        new_message = f"✅ Downloaded {len(processed_files)} media item(s)! Sending..."
        if new_message != current_message_text:
            await status_msg.edit_text(new_message)
        return processed_files

    except Exception as exc:  # noqa: BLE001
        logger.error("Social media download error: %s", exc)
        return []


async def download_tiktok_video(url: str, message: Message) -> List[Path]:
    return await download_social_media_media(
        url,
        message,
        folder_prefix="tiktok_video",
        start_message="🎬 Starting TikTok download...",
        sleep_interval=0.5,
        strip_query=False,
    )


async def download_twitter_video(url: str, message: Message) -> List[Path]:
    return await download_social_media_media(
        url,
        message,
        folder_prefix="twitter_video",
        start_message="🐦 Starting Twitter download...",
        sleep_interval=0.5,
        strip_query=False,
    )


async def download_tiktok_audio(url: str, message: Message) -> Optional[Path]:
    """Download TikTok audio as MP3."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"tiktok_audio_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer("🎵 Starting TikTok audio download...")

        output_template = str(temp_dir / "%(title)s.%(ext)s")

        # Try with best audio extraction first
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
            "--no-check-certificates",
            "--user-agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "--extractor-retries",
            "3",
            "--fragment-retries",
            "3",
            "--retry-sleep",
            "1",
            "--ignore-errors",
            url,
        ]

        cmd_url, cmd_opts = _command_to_opts(command, url)
        success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)

        if not success:
            await status_msg.edit_text("🔄 Trying alternative audio extraction...")
            command_fallback = [
                "yt-dlp",
                "--format",
                "bestaudio/best",
                "--extract-audio",
                "--audio-format",
                "m4a",
                "--audio-quality",
                "0",
                "--output",
                output_template,
                "--no-playlist",
                "--no-check-certificates",
                "--extractor-retries",
                "5",
                "--ignore-errors",
                url,
            ]

            url_fallback, opts_fallback = _command_to_opts(command_fallback, url)
            success, error, _ = await run_ytdlp_in_process(url_fallback, opts_fallback)
            if not success:
                await status_msg.edit_text(f"❌ Audio download failed: {error[:500]}")
                shutil.rmtree(temp_dir, ignore_errors=True)
                return None

        files = list(temp_dir.glob("*.mp3")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm"))
        if not files:
            await status_msg.edit_text("❌ No audio file was downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        audio_file = files[0]
        file_size = get_file_size(audio_file)
        if file_size > MAX_FILE_SIZE:
            await status_msg.edit_text(
                f"❌ Audio file too large ({file_size // (1024 * 1024)}MB). Maximum is 50MB."
            )
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        await status_msg.edit_text("✅ Audio download complete! Sending...")
        return audio_file

    except Exception as exc:
        logger.error("TikTok audio download error: %s", exc)
        return None


async def download_twitter_audio(url: str, message: Message) -> Optional[Path]:
    """Download Twitter/X audio as MP3."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"twitter_audio_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer("🎵 Starting Twitter audio download...")

        output_template = str(temp_dir / "%(title)s.%(ext)s")

        # Try with best audio extraction first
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
            "--no-check-certificates",
            "--user-agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "--extractor-retries",
            "3",
            "--fragment-retries",
            "3",
            "--retry-sleep",
            "1",
            "--ignore-errors",
            url,
        ]

        cmd_url, cmd_opts = _command_to_opts(command, url)
        success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)

        if not success:
            await status_msg.edit_text("🔄 Trying alternative audio extraction...")
            command_fallback = [
                "yt-dlp",
                "--format",
                "bestaudio/best",
                "--extract-audio",
                "--audio-format",
                "m4a",
                "--audio-quality",
                "0",
                "--output",
                output_template,
                "--no-playlist",
                "--no-check-certificates",
                "--extractor-retries",
                "5",
                "--ignore-errors",
                url,
            ]

            url_fallback, opts_fallback = _command_to_opts(command_fallback, url)
            success, error, _ = await run_ytdlp_in_process(url_fallback, opts_fallback)
            if not success:
                await status_msg.edit_text(f"❌ Audio download failed: {error[:500]}")
                shutil.rmtree(temp_dir, ignore_errors=True)
                return None

        files = list(temp_dir.glob("*.mp3")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm"))
        if not files:
            await status_msg.edit_text("❌ No audio file was downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        audio_file = files[0]
        file_size = get_file_size(audio_file)
        if file_size > MAX_FILE_SIZE:
            await status_msg.edit_text(
                f"❌ Audio file too large ({file_size // (1024 * 1024)}MB). Maximum is 50MB."
            )
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        await status_msg.edit_text("✅ Audio download complete! Sending...")
        return audio_file

    except Exception as exc:
        logger.error("Twitter audio download error: %s", exc)
        return None
