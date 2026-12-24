"""media download helpers (extracted from downloads.py)."""

import asyncio
import json
from pathlib import Path
from typing import List, Optional, Tuple

from config import COOKIE_FILE, DOWNLOAD_DIR, MAX_FILE_SIZE, MAX_PLAYLIST_ITEMS, MAX_VIDEO_SIZE, logger
from utils import get_file_size
from ytdlp_helper import run_ytdlp_in_process, build_ytdlp_opts

async def extract_audio_metadata(file_path: Path) -> dict:
    """Extract metadata from audio file using ffprobe."""
    try:
        # Get duration
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json",
            str(file_path)
        ]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, _ = await process.communicate()

        metadata = {}
        if process.returncode == 0:
            info = json.loads(stdout.decode())
            duration = info.get("format", {}).get("duration")
            if duration:
                metadata["duration"] = int(float(duration))

        # Get title and artist from tags
        cmd_tags = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format_tags",
            "-of", "json",
            str(file_path)
        ]
        process_tags = await asyncio.create_subprocess_exec(
            *cmd_tags,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout_tags, _ = await process_tags.communicate()

        if process_tags.returncode == 0:
            info_tags = json.loads(stdout_tags.decode())
            tags = info_tags.get("format", {}).get("tags", {})
            metadata["title"] = tags.get("title") or tags.get("TITLE") or file_path.stem
            metadata["performer"] = tags.get("artist") or tags.get("ARTIST") or tags.get("artist_name") or None

        # If no metadata found, use filename
        if not metadata.get("title"):
            metadata["title"] = file_path.stem

        # Handle both artist string and artists list
        performer = metadata.get("performer")
        if isinstance(performer, list):
            performer = performer[0] if performer else None
        metadata["performer"] = performer

        # Look for separate thumbnail file downloaded by yt-dlp
        # yt-dlp downloads thumbnails with various extensions
        thumb_extensions = [".jpg", ".jpeg", ".png", ".webp"]
        thumb_file = None

        for ext in thumb_extensions:
            potential_thumb = file_path.parent / f"{file_path.stem}{ext}"
            if potential_thumb.exists():
                thumb_file = potential_thumb
                break

        # Also check for yt-dlp's default thumbnail naming
        if not thumb_file:
            for ext in thumb_extensions:
                potential_thumb = file_path.parent / f"{file_path.stem}.jpg"
                if potential_thumb.exists():
                    thumb_file = potential_thumb
                    break

        if thumb_file:
            try:
                # Resize thumbnail to Telegram specs (max 320x320, JPEG, under 200KB)
                resized_thumb = file_path.parent / f"{file_path.stem}_thumb_resized.jpg"
                cmd_resize = [
                    "ffmpeg",
                    "-i",
                    str(thumb_file),
                    "-vf",
                    "scale='min(320,iw)':'min(320,ih)':force_original_aspect_ratio=decrease",
                    "-q:v",
                    "5",  # Quality for JPEG
                    str(resized_thumb),
                    "-y"
                ]
                process_resize = await asyncio.create_subprocess_exec(
                    *cmd_resize,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )
                await process_resize.communicate()

                # Check size and compress further if needed
                if resized_thumb.exists():
                    file_size = resized_thumb.stat().st_size
                    if file_size > 200 * 1024:  # 200KB
                        # Compress more
                        cmd_compress = [
                            "ffmpeg",
                            "-i",
                            str(resized_thumb),
                            "-vf",
                            "scale='min(300,iw)':'min(300,ih)':force_original_aspect_ratio=decrease",
                            "-q:v",
                            "8",
                            str(resized_thumb),
                            "-y"
                        ]
                        process_compress = await asyncio.create_subprocess_exec(
                            *cmd_compress,
                            stdout=asyncio.subprocess.PIPE,
                            stderr=asyncio.subprocess.PIPE
                        )
                        await process_compress.communicate()

                    if resized_thumb.exists() and resized_thumb.stat().st_size <= 200 * 1024:
                        metadata["thumbnail"] = resized_thumb

                # Clean up original thumbnail
                thumb_file.unlink(missing_ok=True)
            except Exception as exc:
                logger.debug("Error processing thumbnail: %s", exc)

        return metadata
    except Exception as exc:
        logger.error("Error extracting audio metadata: %s", exc)
        return {"title": file_path.stem, "duration": None, "performer": None, "thumbnail": None}


def _command_to_opts(command: list[str], url: str) -> tuple[str, dict]:
    """
    Convert yt-dlp CLI command list to options dictionary and extract URL.
    
    Args:
        command: List of CLI arguments (e.g., ["yt-dlp", "--format", "best", url])
        url: The URL to download
        
    Returns:
        Tuple of (url, opts_dict)
    """
    from config import YTDLP_CONCURRENT_FRAGMENTS
    
    # Track parameters for build_ytdlp_opts
    extract_audio = False
    audio_format = "m4a"
    audio_quality = "0"
    embed_thumbnail = False
    add_metadata = False
    cookies_file = None
    use_cookies = True
    
    # Other valid opts parameters
    format_selector = None
    output_template = None
    no_playlist = True
    max_playlist_items = None
    max_filesize = None
    merge_output_format = None
    sleep_interval = None
    overwrites = None
    
    i = 1  # Skip "yt-dlp"
    while i < len(command):
        arg = command[i]
        
        if arg == "--format" or arg == "-f":
            format_selector = command[i + 1]
            i += 2
        elif arg == "--output" or arg == "-o":
            output_template = command[i + 1]
            i += 2
        elif arg == "--merge-output-format":
            merge_output_format = command[i + 1]
            i += 2
        elif arg == "--extract-audio":
            extract_audio = True
            i += 1
        elif arg == "--embed-thumbnail":
            embed_thumbnail = True
            i += 1
        elif arg == "--add-metadata":
            add_metadata = True
            i += 1
        elif arg == "--audio-format":
            audio_format = command[i + 1]
            i += 2
        elif arg == "--audio-quality":
            audio_quality = command[i + 1]
            i += 2
        elif arg == "--writethumbnail":
            # This is handled by embed_thumbnail
            i += 1
        elif arg == "--cookies":
            cookie_path = Path(command[i + 1])
            if cookie_path.exists():
                cookies_file = str(cookie_path)
                use_cookies = True
            else:
                use_cookies = False
            i += 2
        elif arg == "--no-playlist":
            no_playlist = True
            i += 1
        elif arg == "--yes-playlist":
            no_playlist = False
            i += 1
        elif arg == "--playlist-end":
            max_playlist_items = int(command[i + 1])
            i += 2
        elif arg == "--sleep-interval":
            sleep_interval = float(command[i + 1])
            i += 2
        elif arg == "--no-overwrites":
            overwrites = False
            i += 2
        elif arg == "--max-filesize":
            max_filesize = int(command[i + 1])
            i += 2
        elif arg == "--extractor-retries":
            # Handled by build_ytdlp_opts default
            i += 2
        elif arg == "--fragment-retries":
            # Handled by build_ytdlp_opts default
            i += 2
        elif arg == "--retry-sleep":
            # Handled by build_ytdlp_opts default
            i += 2
        elif arg == "--no-check-certificates":
            # Skip - we want proper TLS verification
            i += 1
        elif arg == "--ignore-errors":
            # Skip - we want real errors
            i += 1
        elif arg == "--no-warnings":
            # Handled by build_ytdlp_opts default
            i += 1
        elif arg == "--force-ipv4":
            # Handled by build_ytdlp_opts default
            i += 1
        elif arg == "--geo-bypass":
            # Handled by build_ytdlp_opts default
            i += 1
        else:
            # Skip unknown args
            i += 1
    
    # Build opts using build_ytdlp_opts with all parameters
    opts = build_ytdlp_opts(
        format_selector=format_selector,
        output_template=output_template,
        no_playlist=no_playlist,
        max_filesize=max_filesize,
        max_playlist_items=max_playlist_items,
        extract_audio=extract_audio,
        audio_format=audio_format,
        audio_quality=audio_quality,
        embed_thumbnail=embed_thumbnail,
        add_metadata=add_metadata,
        cookies_file=cookies_file,
        use_cookies=use_cookies,
        merge_output_format=merge_output_format,
        sleep_interval=sleep_interval,
        overwrites=overwrites,
    )

    logger.info("Final opts for yt-dlp: %s", opts)

    return url, opts


async def _is_telegram_compatible_video(file_path: Path) -> bool:
    """
    Check if video is already in Telegram-compatible format (H.264/AAC in MP4).
    
    Returns True if the video can be remuxed instead of re-encoded.
    """
    try:
        # Use ffprobe to check video codec
        cmd = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=codec_name",
            "-of", "json",
            str(file_path)
        ]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        
        if process.returncode != 0:
            return False
        
        info = json.loads(stdout.decode())
        streams = info.get("streams", [])
        if not streams:
            return False
        
        vcodec = streams[0].get("codec_name", "").lower()
        
        # Check if video codec is H.264 (avc, h264)
        is_h264 = vcodec in ("h264", "avc1")
        
        # Check audio codec
        cmd_audio = [
            "ffprobe",
            "-v", "error",
            "-select_streams", "a:0",
            "-show_entries", "stream=codec_name",
            "-of", "json",
            str(file_path)
        ]
        process_audio = await asyncio.create_subprocess_exec(
            *cmd_audio,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        stdout_audio, stderr_audio = await process_audio.communicate()
        
        if process_audio.returncode != 0:
            return False
        
        info_audio = json.loads(stdout_audio.decode())
        streams_audio = info_audio.get("streams", [])
        if not streams_audio:
            # No audio stream is acceptable for some videos
            return is_h264
        
        acodec = streams_audio[0].get("codec_name", "").lower()
        is_aac = acodec == "aac"
        
        return is_h264 and is_aac
        
    except (asyncio.TimeoutError, json.JSONDecodeError, FileNotFoundError, Exception):
        return False


def _build_format_selectors(max_height: int, enforce_avc: bool) -> tuple[str, str]:
    if enforce_avc:
        format_selector = (
            f"bv*[height<={max_height}][ext=mp4][vcodec^=avc1]+ba[ext=m4a]/"
            f"bv*[height<={max_height}][vcodec^=avc1]+ba/"
            f"bestvideo[height<={max_height}][ext=mp4][vcodec^=avc1]+bestaudio/"
            f"bestvideo[height<={max_height}][vcodec^=avc1]+bestaudio/"
            f"best[height<={max_height}][ext=mp4]/"
            f"best[height<={max_height}]/"
            "best"
        )
        fallback_selector = (
            f"bv*[height<={max_height}][ext=mp4][vcodec^=avc1]+ba/best"
        )
    else:
        format_selector = (
            f"bestvideo[height<={max_height}][ext=mp4]+bestaudio/"
            f"bestvideo[height<={max_height}]+bestaudio/"
            f"best[height<={max_height}][ext=mp4]/"
            f"best[height<={max_height}]/"
            "best"
        )
        fallback_selector = (
            f"bestvideo[height<={max_height}]+bestaudio/best"
        )

    return format_selector, fallback_selector


async def compress_video(input_path: Path, max_size: int) -> Optional[Path]:
    """
    Compress video with ffmpeg to fit within Telegram size limits.
    Uses remux (-c copy) if format is already compatible, otherwise re-encodes.
    """
    compressed_path = input_path.with_name(f"{input_path.stem}_compressed.mp4")

    # Check if video is already Telegram-compatible (H.264/AAC)
    is_compatible = await _is_telegram_compatible_video(input_path)
    
    if is_compatible:
        # Try remux first (much faster)
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(compressed_path),
        ]
        
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await process.communicate()

            if process.returncode == 0 and get_file_size(compressed_path) <= max_size:
                input_path.unlink(missing_ok=True)
                logger.info("Video remuxed successfully (no re-encoding)")
                return compressed_path
            
            # Remux failed or still too large, fall back to re-encoding
            if compressed_path.exists():
                compressed_path.unlink(missing_ok=True)
            logger.info("Remux failed or file too large, falling back to re-encoding")
        except FileNotFoundError:
            logger.error("ffmpeg not found. Install ffmpeg to enable video compression.")
            return None

    # Re-encode (slower but more effective for size reduction)
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-vf",
        "scale='min(iw,1280)':'min(ih,720)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v",
        "libx264",
        "-preset",
        "faster",
        "-crf",
        "28",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(compressed_path),
    ]

    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()

        if process.returncode != 0:
            logger.error("Video compression failed: %s", stderr.decode("utf-8", "ignore"))
            if compressed_path.exists():
                compressed_path.unlink(missing_ok=True)
            return None

        if get_file_size(compressed_path) <= max_size:
            input_path.unlink(missing_ok=True)
            return compressed_path

        logger.warning(
            "Compressed video still exceeds limit: %s MB",
            get_file_size(compressed_path) // (1024 * 1024),
        )
        compressed_path.unlink(missing_ok=True)
        return None

    except FileNotFoundError:
        logger.error("ffmpeg not found. Install ffmpeg to enable video compression.")
        return None
