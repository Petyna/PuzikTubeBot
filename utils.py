import asyncio
import json
import logging
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse, urlunparse

from config import COOKIE_FILE

logger = logging.getLogger(__name__)


URL_REGEX = re.compile(r"(https?://[^\s]+)", re.IGNORECASE)

# Tracking parameters to strip from URLs
# Note: 'list' is NOT included as it's a legitimate YouTube playlist parameter
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "si", "s", "feature", "fbclid", "gclid", "_ga", "mc_cid", "mc_eid",
    "ref", "ref_", "share", "t", "index", "time_continue"
}


def normalize_url(url: str) -> str:
    """
    Normalize URL by stripping tracking parameters.
    
    Args:
        url: URL to normalize
        
    Returns:
        Normalized URL with tracking parameters removed
    """
    try:
        parsed = urlparse(url)
        if not parsed.query:
            return url
        
        query_params = parse_qs(parsed.query, keep_blank_values=True)
        
        # Remove tracking parameters
        filtered_params = {
            k: v for k, v in query_params.items()
            if k not in TRACKING_PARAMS
        }
        
        # Rebuild query string
        if filtered_params:
            new_query = "&".join(
                f"{k}={v[0] if len(v) == 1 else '&'.join(v)}"
                for k, v in sorted(filtered_params.items())
            )
        else:
            new_query = ""
        
        # Rebuild URL
        normalized = urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            new_query,
            ""  # Remove fragment
        ))
        
        return normalized if normalized else url
    except Exception:
        return url


def clean_filename(filename: str) -> str:
    """Clean filename for safe file system usage."""
    filename = re.sub(r'[<>:"/\\|?*]', '', filename)
    if len(filename) > 200:
        name, ext = os.path.splitext(filename)
        filename = name[:200] + ext
    return filename


def get_file_size(filepath: Path) -> int:
    """Get file size in bytes."""
    return filepath.stat().st_size if filepath.exists() else 0


def is_youtube_url(url: str) -> bool:
    """Validate if URL is from YouTube."""
    youtube_regex = r"(https?://)?([a-zA-Z0-9-]+\.)?(youtube\.com|youtu\.be|youtube-nocookie\.com)/.+"
    return bool(re.match(youtube_regex, url))


def is_soundcloud_url(url: str) -> bool:
    """Validate if URL is from SoundCloud."""
    soundcloud_regex = r"(https?://)?([a-zA-Z0-9-]+\.)?soundcloud\.com/.+"
    return bool(re.match(soundcloud_regex, url))


def is_spotify_url(url: str) -> bool:
    """Validate if URL is from Spotify."""
    spotify_regex = r"(https?://)?open\.spotify\.com/.+"
    return bool(re.match(spotify_regex, url))




def is_tiktok_url(url: str) -> bool:
    """Validate if URL is from TikTok."""
    tiktok_regex = r"(https?://)?([a-zA-Z0-9-]+\.)?tiktok\.com/.+"
    return bool(re.match(tiktok_regex, url))


def is_twitter_url(url: str) -> bool:
    """Validate if URL is from Twitter/X."""
    twitter_regex = r"(https?://)?([a-zA-Z0-9-]+\.)?(twitter\.com|x\.com)/.+"
    return bool(re.match(twitter_regex, url))


def get_link_service(url: str) -> Optional[str]:
    """Return service identifier for the provided URL."""
    if is_youtube_url(url):
        return "youtube"
    if is_soundcloud_url(url):
        return "soundcloud"
    if is_spotify_url(url):
        return "spotify"
    if is_tiktok_url(url):
        return "tiktok"
    if is_twitter_url(url):
        return "twitter"
    return None


def get_spotify_resource_type(url: str) -> Optional[str]:
    """Return Spotify resource type based on URL path."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return None

    path_parts = [part for part in parsed.path.split("/") if part]
    if not path_parts:
        return None

    resource_type = path_parts[0]
    valid_types = {
        "track",
        "playlist",
        "album",
        "artist",
        "show",
        "episode",
    }

    if resource_type == "embed" and len(path_parts) > 1:
        resource_type = path_parts[1]

    return resource_type if resource_type in valid_types else None


def extract_first_url(text: str) -> Optional[str]:
    """Extract the first URL-like substring from arbitrary text."""
    if not text:
        return None

    match = URL_REGEX.search(text)
    if not match:
        return None

    url = match.group(1)
    trailing_chars = ".,!?:;)\"'[]"
    return url.rstrip(trailing_chars)


async def get_available_video_qualities(url: str) -> List[int]:
    """Return list of available AVC heights (e.g., 1080, 720) for the given video."""
    from cache_manager import get_cache_manager
    from config import CACHE_ENABLED
    from ytdlp_helper import build_ytdlp_opts, run_ytdlp_in_process
    
    # Check metadata cache first
    if CACHE_ENABLED:
        cache_mgr = get_cache_manager()
        cached_info = await cache_mgr.get_metadata(url)
        if cached_info:
            heights = _extract_heights_from_info(cached_info)
            if heights:
                logger.debug("Using cached qualities for URL: %s", url)
                return heights
    
    # Try with cookies first, then without
    opts = build_ytdlp_opts(
        skip_download=True,
        dump_json=True,
        cookies_file=str(COOKIE_FILE) if COOKIE_FILE.exists() else None,
        use_cookies=True,
    )

    success, error, info_dict = await run_ytdlp_in_process(url, opts)
    if not success or not info_dict:
        # Retry without cookies
        opts_no_cookies = build_ytdlp_opts(
            skip_download=True,
            dump_json=True,
            use_cookies=False,
        )
        success, error, info_dict = await run_ytdlp_in_process(url, opts_no_cookies)
    
    if not success or not info_dict:
        return []

    # Cache the metadata
    if CACHE_ENABLED:
        await cache_mgr.set_metadata(url, info_dict)

    return _extract_heights_from_info(info_dict)


def _extract_heights_from_info(info: Dict[str, Any]) -> List[int]:
    """Extract available heights from yt-dlp info_dict."""
    heights: set[int] = set()
    for fmt in info.get("formats", []):
        height = fmt.get("height")
        vcodec = fmt.get("vcodec") or ""

        if not height or vcodec == "none":
            continue

        if "avc1" in vcodec:
            if height >= 1080:
                heights.add(1080)
            elif height >= 720:
                heights.add(720)

    return sorted(heights, reverse=True)


async def get_youtube_resource_info(url: str) -> Dict[str, Any] | None:
    """Return metadata describing whether a YouTube URL is a single video or playlist."""
    from cache_manager import get_cache_manager
    from config import CACHE_ENABLED
    from ytdlp_helper import build_ytdlp_opts, run_ytdlp_in_process
    
    # Check metadata cache first
    if CACHE_ENABLED:
        cache_mgr = get_cache_manager()
        cached_info = await cache_mgr.get_metadata(url)
        if cached_info:
            entries = cached_info.get("entries") or []
            is_playlist = bool(entries) or cached_info.get("_type") == "playlist"
            entry_count = len(entries)
            logger.debug("Using cached resource info for URL: %s", url)
            return {
                "is_playlist": is_playlist,
                "entry_count": entry_count if is_playlist else (1 if cached_info else 0),
                "title": cached_info.get("title"),
                "uploader": cached_info.get("uploader") or cached_info.get("channel"),
            }
    
    # Try with cookies first, then without
    opts = build_ytdlp_opts(
        skip_download=True,
        dump_json=True,
        flat_playlist=True,
        cookies_file=str(COOKIE_FILE) if COOKIE_FILE.exists() else None,
        use_cookies=True,
    )

    success, error, info = await run_ytdlp_in_process(url, opts)
    if not success or not info:
        opts_no_cookies = build_ytdlp_opts(
            skip_download=True,
            dump_json=True,
            flat_playlist=True,
            use_cookies=False,
        )
        success, error, info = await run_ytdlp_in_process(url, opts_no_cookies)
    
    if not success or not info:
        return None

    # Cache the metadata
    if CACHE_ENABLED:
        await cache_mgr.set_metadata(url, info)

    entries = info.get("entries") or []
    is_playlist = bool(entries) or info.get("_type") == "playlist"
    entry_count = len(entries)

    return {
        "is_playlist": is_playlist,
        "entry_count": entry_count if is_playlist else (1 if info else 0),
        "title": info.get("title"),
        "uploader": info.get("uploader") or info.get("channel"),
    }


async def get_soundcloud_resource_info(url: str) -> Dict[str, Any] | None:
    """Return metadata describing whether SoundCloud URL is track or playlist."""
    from ytdlp_helper import build_ytdlp_opts, run_ytdlp_in_process
    
    opts = build_ytdlp_opts(
        skip_download=True,
        dump_json=True,
    )
    
    success, error, info = await run_ytdlp_in_process(url, opts)
    if not success or not info:
        return None

    is_playlist = bool(info.get("entries")) or info.get("_type") == "playlist"
    entry_count = len(info.get("entries", []) or [])

    return {
        "is_playlist": is_playlist,
        "entry_count": entry_count,
        "title": info.get("title"),
        "uploader": info.get("uploader"),
    }
