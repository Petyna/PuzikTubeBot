import asyncio
import json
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
            sleep_interval = int(command[i + 1])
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


async def download_video(
    url: str,
    message: Message,
    preferred_quality: int | None = None,
    *,
    enforce_avc: bool = True,
    folder_prefix: str = "video",
    start_message: str | None = None,
    use_cookies: bool = True,
    extra_args: List[str] | None = None,
) -> Optional[Path]:
    """Download video, favoring the specified quality when provided."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"{folder_prefix}_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer(start_message or "📥 Starting video download...")

        output_template = str(temp_dir / "%(title)s.%(ext)s")
        max_height = preferred_quality or 1080
        format_selector, fallback_selector = _build_format_selectors(max_height, enforce_avc)

        extras = extra_args or []

        command = [
            "yt-dlp",
            "--format",
            format_selector,
            "--merge-output-format",
            "mp4",
            "--output",
            output_template,
            "--no-playlist",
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
            "--force-ipv4",
            "--geo-bypass",
        ]

        if use_cookies:
            command.extend([
                "--cookies",
                "cookies.txt",
            ])

        command.extend(extras)
        command.append(url)

        url, opts = _command_to_opts(command, url)
        success, error, _ = await run_ytdlp_in_process(url, opts)

        if not success:
            await status_msg.edit_text("🔄 Trying alternative download method...")
            command_fallback = [
                "yt-dlp",
                "--format",
                fallback_selector,
                "--merge-output-format",
                "mp4",
                "--output",
                output_template,
                "--no-playlist",
                "--max-filesize",
                f"{MAX_VIDEO_SIZE}",
                "--no-check-certificates",
                "--user-agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "--extractor-retries",
                "5",
                "--ignore-errors",
                "--no-warnings",
                "--force-ipv4",
                "--geo-bypass",
            ]

            if use_cookies:
                command_fallback.extend([
                    "--cookies",
                    "cookies.txt",
                ])

            command_fallback.extend(extras)
            command_fallback.append(url)

            url_fallback, opts_fallback = _command_to_opts(command_fallback, url)
            success, error, _ = await run_ytdlp_in_process(url_fallback, opts_fallback)
            if not success:
                await status_msg.edit_text(f"❌ Download failed: {error[:500]}")
                shutil.rmtree(temp_dir, ignore_errors=True)
                return None

        files = list(temp_dir.glob("*"))
        if not files:
            await status_msg.edit_text("❌ No file was downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        downloaded_file = files[0]
        file_size = get_file_size(downloaded_file)
        if file_size > MAX_VIDEO_SIZE:
            await status_msg.edit_text(
                "⚙️ Video is too large. Compressing to fit Telegram limits..."
            )

            compressed_path = await compress_video(downloaded_file, MAX_VIDEO_SIZE)

            if not compressed_path:
                await status_msg.edit_text(
                    f"❌ File too large even after compression ({file_size // (1024 * 1024)}MB)."
                )
                shutil.rmtree(temp_dir, ignore_errors=True)
                return None

            downloaded_file = compressed_path
            file_size = get_file_size(downloaded_file)

        await status_msg.edit_text(
            f"✅ Download complete! Final size: {file_size // (1024 * 1024)}MB. Sending video(s)..."
        )
        return downloaded_file

    except Exception as exc:  # noqa: BLE001
        logger.error("Video download error: %s", exc)
        return None


async def download_youtube_playlist_videos(
    url: str,
    message: Message,
    preferred_quality: int | None = None,
    *,
    enforce_avc: bool = True,
) -> List[Path]:
    """Download YouTube playlist videos, returning processed file paths."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"yt_playlist_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer("📥 Starting playlist video download...")

        output_template = str(temp_dir / "%(playlist_index)03d - %(title)s.%(ext)s")
        max_height = preferred_quality or 1080
        format_selector, fallback_selector = _build_format_selectors(max_height, enforce_avc)

        base_command = [
            "yt-dlp",
            "--format",
            format_selector,
            "--merge-output-format",
            "mp4",
            "--output",
            output_template,
            "--yes-playlist",
            "--playlist-end",
            str(MAX_PLAYLIST_ITEMS),
            "--no-check-certificates",
            "--user-agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "--add-header",
            "Accept-Language:en-US,en;q=0.9",
            "--cookies",
            "cookies.txt",
            "--extractor-retries",
            "3",
            "--fragment-retries",
            "3",
            "--retry-sleep",
            "1",
            "--ignore-errors",
            "--no-warnings",
            "--force-ipv4",
            "--geo-bypass",
            url,
        ]

        url, opts = _command_to_opts(base_command, url)
        success, error, _ = await run_ytdlp_in_process(url, opts)

        if not success:
            await status_msg.edit_text("🔄 Trying alternative playlist video method...")
            fallback_command = [
                "yt-dlp",
                "--format",
                fallback_selector,
                "--merge-output-format",
                "mp4",
                "--output",
                output_template,
                "--yes-playlist",
                "--playlist-end",
                str(MAX_PLAYLIST_ITEMS),
                "--no-check-certificates",
                "--user-agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "--add-header",
                "Accept-Language:en-US,en;q=0.9",
                "--cookies",
                "cookies.txt",
                "--extractor-retries",
                "5",
                "--ignore-errors",
                "--no-warnings",
                "--force-ipv4",
                "--geo-bypass",
                url,
            ]

            url_fallback, opts_fallback = _command_to_opts(fallback_command, url)
            success, error, _ = await run_ytdlp_in_process(url_fallback, opts_fallback)
            if not success:
                new_message = f"❌ Download failed: {error[:500]}"
                if new_message != current_message_text:
                    await status_msg.edit_text(new_message)
                shutil.rmtree(temp_dir, ignore_errors=True)
                return []

        files = sorted(
            path
            for path in temp_dir.iterdir()
            if path.is_file() and path.suffix.lower() in supported_extensions
        )
        if not files:
            new_message = "❌ No media files were downloaded"
            if new_message != current_message_text:
                await status_msg.edit_text(new_message)
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        processed: List[Path] = []
        for video_path in files:
            file_size = get_file_size(video_path)
            if file_size > MAX_VIDEO_SIZE:
                new_message = f"⚙️ Compressing {video_path.stem} to fit Telegram limits..."
                if new_message != current_message_text:
                    await status_msg.edit_text(new_message)
                    current_message_text = new_message
                compressed = await compress_video(video_path, MAX_VIDEO_SIZE)
                if not compressed:
                    logger.warning(
                        "Skipping %s due to size after compression", video_path.name
                    )
                    continue
                video_path = compressed

            processed.append(video_path)

        if not processed:
            new_message = "❌ No videos are within Telegram limits"
            if new_message != current_message_text:
                await status_msg.edit_text(new_message)
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        new_message = f"✅ Downloaded {len(processed)} video(s)! Sending..."
        if new_message != current_message_text:
            await status_msg.edit_text(new_message)
        return processed

    except Exception as exc:  # noqa: BLE001
        logger.error("YouTube playlist video download error: %s", exc)
        return []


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


async def download_audio(url: str, message: Message) -> Optional[Path]:
    """Download audio as MP3."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"audio_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer("🎵 Starting audio download...")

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
            "--no-check-certificates",
            "--user-agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "--add-header",
            "Accept-Language:en-US,en;q=0.9",
            "--cookies",
            "cookies.txt",
            "--extractor-retries",
            "3",
            "--fragment-retries",
            "3",
            "--retry-sleep",
            "1",
            "--ignore-errors",
            "--no-warnings",
            "--force-ipv4",
            "--geo-bypass",
            url,
        ]

        cmd_url, cmd_opts = _command_to_opts(command, url)
        success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)
        logger.info("Audio download success=%s, error=%s", success, error)

        if not success:
            await status_msg.edit_text("🔄 Trying without cookies...")
            command_fallback = [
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
                "--extractor-retries",
                "5",
                "--ignore-errors",
                "--no-warnings",
                "--force-ipv4",
                "--geo-bypass",
                url,
            ]

            url_fallback, opts_fallback = _command_to_opts(command_fallback, url)
            success, error, _ = await run_ytdlp_in_process(url_fallback, opts_fallback)
            if not success:
                await status_msg.edit_text(f"❌ Download failed: {error[:500]}")
                shutil.rmtree(temp_dir, ignore_errors=True)
                return None

        all_files = list(temp_dir.glob("*"))
        logger.info("All files in temp dir after download: %s", all_files)
        files = list(temp_dir.glob("*.mp3")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm"))
        if not files:
            await status_msg.edit_text("❌ No audio file was downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        downloaded_file = files[0]
        file_size = get_file_size(downloaded_file)
        if file_size > MAX_FILE_SIZE:
            await status_msg.edit_text(
                f"❌ File too large ({file_size // (1024 * 1024)}MB). Maximum is 50MB."
            )
            shutil.rmtree(temp_dir, ignore_errors=True)
            return None

        await status_msg.edit_text("✅ Download complete! Sending audio...")
        return downloaded_file

    except Exception as exc:  # noqa: BLE001
        logger.error("Audio download error: %s", exc)
        return None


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


async def download_playlist_audio(url: str, message: Message) -> List[Path]:
    """Download playlist as MP3 files."""
    try:
        download_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_dir = DOWNLOAD_DIR / f"playlist_{download_id}"
        temp_dir.mkdir(exist_ok=True)

        status_msg = await message.answer("📝 Starting playlist download...")

        output_template = str(temp_dir / "%(playlist_index)s - %(title)s.%(ext)s")
        base_command = [
            "yt-dlp",
            "--format",
            "bestaudio/best",
            "--ignore-errors",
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
            "--no-check-certificates",
            "--user-agent",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "--cookies",
            "cookies.txt",
            "--extractor-retries",
            "3",
            "--fragment-retries",
            "3",
            "--retry-sleep",
            "1",
            "--no-overwrites",
            "--no-warnings",
            "--force-ipv4",
            "--geo-bypass",
            url,
        ]

        cmd_url, cmd_opts = _command_to_opts(base_command, url)
        success, error, _ = await run_ytdlp_in_process(cmd_url, cmd_opts)
        if not success:
            await status_msg.edit_text("🔄 Trying simplified playlist download...")
            fallback_command = [
                "yt-dlp",
                "--ignore-errors",
                "--extract-audio",
                "--audio-format",
                "mp3",
                "--audio-quality",
                "5",
                "--output",
                output_template,
                "--yes-playlist",
                "--playlist-end",
                str(MAX_PLAYLIST_ITEMS),
                "--no-check-certificates",
                "--user-agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "--cookies",
                "cookies.txt",
                "--extractor-retries",
                "5",
                "--no-warnings",
                "--force-ipv4",
                "--geo-bypass",
                url,
            ]

            url_fallback, opts_fallback = _command_to_opts(fallback_command, url)
            success, error, _ = await run_ytdlp_in_process(url_fallback, opts_fallback)
            if not success:
                await status_msg.edit_text(f"❌ Download failed: {error[:500]}")
                shutil.rmtree(temp_dir, ignore_errors=True)
                return []

        files = list(temp_dir.glob("*.mp3")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm")) + list(temp_dir.glob("*.m4a")) + list(temp_dir.glob("*.webm"))
        if not files:
            await status_msg.edit_text("❌ No audio files were downloaded")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return []

        files.sort(key=lambda item: item.name)

        valid_files = [
            file for file in files if get_file_size(file) <= MAX_FILE_SIZE
        ]

        if valid_files:
            await status_msg.edit_text(
                f"✅ Downloaded {len(valid_files)} tracks! Sending..."
            )
        else:
            await status_msg.edit_text("❌ All files are too large to send")
            shutil.rmtree(temp_dir, ignore_errors=True)

        return valid_files

    except Exception as exc:  # noqa: BLE001
        logger.error("Playlist download error: %s", exc)
        return []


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