"""In-process yt-dlp helper using ThreadPoolExecutor for faster execution."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Optional, Tuple

import yt_dlp

from config import (
    MAX_PLAYLIST_ITEMS,
    YTDLP_CONCURRENT_FRAGMENTS,
    YTDLP_PROXY,
    logger,
)

# Thread pool for blocking yt-dlp operations
_executor: Optional[ThreadPoolExecutor] = None
_MAX_WORKERS = 4


def get_executor() -> ThreadPoolExecutor:
    """Get or create the global thread pool executor."""
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=_MAX_WORKERS, thread_name_prefix="ytdlp")
    return _executor


def build_ytdlp_opts(
    format_selector: Optional[str] = None,
    output_template: Optional[str] = None,
    no_playlist: bool = True,
    max_filesize: Optional[int] = None,
    max_playlist_items: Optional[int] = None,
    extract_audio: bool = False,
    audio_format: str = "m4a",
    audio_quality: str = "0",
    embed_thumbnail: bool = False,
    add_metadata: bool = False,
    skip_download: bool = False,
    dump_json: bool = False,
    flat_playlist: bool = False,
    cookies_file: Optional[str] = None,
    concurrent_fragments: Optional[int] = None,
    use_cookies: bool = True,
    merge_output_format: Optional[str] = None,
    sleep_interval: Optional[int] = None,
    overwrites: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Build yt-dlp options dictionary.
    
    This function is used by downloads.py's _command_to_opts helper to convert
    CLI argument lists into yt-dlp option dictionaries for in-process execution.
    """
    opts: Dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "extractor_retries": 3,
        "fragment_retries": 3,
        "retry_sleep": 1,
        "force_ipv4": True,
        "geo_bypass": True,
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "http_headers": {
            "Accept-Language": "en-US,en;q=0.9",
        },
        "js_runtimes": {"node": {}},
    }

    # Proxy
    if YTDLP_PROXY:
        opts["proxy"] = YTDLP_PROXY

    # Concurrent fragment downloads
    if concurrent_fragments is None:
        concurrent_fragments = YTDLP_CONCURRENT_FRAGMENTS
    if concurrent_fragments > 0:
        opts["concurrent_fragment_downloads"] = concurrent_fragments

    # Format selector (prefer native M4A)
    if format_selector:
        opts["format"] = format_selector
    elif extract_audio:
        # Prefer native M4A to avoid re-encoding
        opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"

    # Output template
    if output_template:
        opts["outtmpl"] = output_template

    # Merge output format
    if merge_output_format:
        opts["merge_output_format"] = merge_output_format

    # Sleep interval
    if sleep_interval:
        opts["sleep_interval"] = sleep_interval

    # Overwrites
    if overwrites is not None:
        opts["overwrites"] = overwrites

    # Playlist handling
    if no_playlist:
        opts["noplaylist"] = True
    else:
        if max_playlist_items:
            opts["playlistend"] = max_playlist_items
        else:
            opts["playlistend"] = MAX_PLAYLIST_ITEMS

    # Max file size
    if max_filesize:
        opts["max_filesize"] = max_filesize

    # Audio extraction with postprocessors
    if extract_audio:
        opts["postprocessors"] = []
        # Extract audio to specified format
        opts["postprocessors"].append({
            "key": "FFmpegExtractAudio",
            "preferredcodec": audio_format,
            "preferredquality": audio_quality,
        })
        logger.info("Audio postprocessor configured: codec=%s, quality=%s", audio_format, audio_quality)
        
        if embed_thumbnail:
            opts["writethumbnail"] = True
            # Convert thumbnail to JPG
            opts["postprocessors"].append({
                "key": "FFmpegThumbnailsConvertor",
                "format": "jpg",
            })
            # Note: FFmpegEmbedThumbnail is causing errors, so we skip it
            # The thumbnail will be handled separately for Telegram
        
        if add_metadata:
            opts["postprocessors"].append({"key": "FFmpegMetadata"})
    elif embed_thumbnail:
        # writethumbnail without audio extraction
        opts["writethumbnail"] = True

    # Skip download (metadata only)
    if skip_download:
        opts["skip_download"] = True

    # Dump JSON
    if dump_json:
        opts["dump_single_json"] = True
        if flat_playlist:
            opts["flat_playlist"] = True

    # Cookies (use cookiefile key, not cookies_file)
    if use_cookies and cookies_file:
        opts["cookiefile"] = str(cookies_file)

    return opts


def _ytdlp_download_sync(url: str, opts: Dict[str, Any]) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Synchronous yt-dlp download (runs in thread pool)."""
    try:
        info_dict: Optional[Dict[str, Any]] = None
        
        # Capture info_dict if skip_download or dump_json
        if opts.get("skip_download") or opts.get("dump_single_json"):
            with yt_dlp.YoutubeDL(opts) as ydl:
                info_dict = ydl.extract_info(url, download=False)
            return True, "", info_dict
        
        # Regular download - set progress hook BEFORE creating YoutubeDL
        def _hook(d: Dict[str, Any]) -> None:
            nonlocal info_dict
            if d["status"] == "finished" and info_dict is None:
                info_dict = d.get("info_dict")
        
        opts["progress_hooks"] = [_hook]
        
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
            
        return True, "", info_dict
    except Exception as exc:
        logger.error("yt-dlp in-process error: %s", exc)
        return False, str(exc), None


async def run_ytdlp_in_process(
    url: str,
    opts: Dict[str, Any],
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Run yt-dlp in-process using thread pool executor.
    
    Args:
        url: URL to download
        opts: yt-dlp options dictionary
        
    Returns:
        Tuple of (success, error_message, info_dict)
    """
    executor = get_executor()
    loop = asyncio.get_running_loop()
    
    try:
        success, error, info_dict = await loop.run_in_executor(
            executor,
            _ytdlp_download_sync,
            url,
            opts,
        )
        return success, error, info_dict
    except Exception as exc:
        logger.error("yt-dlp executor error: %s", exc)
        return False, str(exc), None


async def shutdown_executor() -> None:
    """Shutdown the thread pool executor."""
    global _executor
    if _executor is not None:
        _executor.shutdown(wait=True)
        _executor = None
        logger.info("yt-dlp thread pool executor shut down")
