"""Unofficial, key-free Spotify metadata resolver using __NEXT_DATA__ from embed pages."""

import asyncio
import json
import logging
import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import aiohttp

from cache_manager import get_cache_manager
from config import CACHE_ENABLED, MAX_PLAYLIST_ITEMS, logger
from ytdlp_helper import build_ytdlp_opts, run_ytdlp_in_process


def normalize_spotify_url(url: str) -> str:
    """Normalize Spotify URL to extract ID and type."""
    # Extract type and ID from URL
    match = re.search(r'/(track|album|playlist)/([a-zA-Z0-9]+)', url)
    if match:
        return f"{match.group(1)}:{match.group(2)}"
    return url


async def fetch_spotify_embed_data(spotify_type: str, spotify_id: str) -> Optional[Dict[str, Any]]:
    """Fetch __NEXT_DATA__ from Spotify embed page."""
    embed_url = f"https://open.spotify.com/embed/{spotify_type}/{spotify_id}"
    
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.get(embed_url) as response:
                if response.status != 200:
                    logger.error("Spotify embed returned status %d", response.status)
                    return None
                
                html = await response.text()
                
                # Extract __NEXT_DATA__ JSON
                match = re.search(
                    r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.DOTALL
                )
                if not match:
                    logger.error("Could not find __NEXT__ in Spotify embed page")
                    return None
                
                try:
                    data = json.loads(match.group(1))
                    # Log the structure for debugging
                    entity_path = data.get("props", {}).get("pageProps", {}).get("state", {}).get("data", {}).get("entity")
                    if entity_path:
                        logger.debug("Spotify __NEXT_DATA__ entity keys: %s", list(entity_path.keys()) if isinstance(entity_path, dict) else type(entity_path))
                        if isinstance(entity_path, dict) and "artists" in entity_path:
                            logger.debug("Spotify __NEXT_DATA__ artists: %s", entity_path.get("artists"))
                    return data
                except json.JSONDecodeError as exc:
                    logger.error("Failed to parse __NEXT_DATA__ JSON: %s", exc)
                    return None
                    
    except asyncio.TimeoutError:
        logger.error("Spotify embed request timed out")
        return None
    except Exception as exc:
        logger.error("Error fetching Spotify embed data: %s", exc)
        return None


def extract_track_metadata(next_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Extract track metadata from __NEXT_DATA__."""
    try:
        # Navigate the nested structure
        props = next_data.get("props", {})
        page_props = props.get("pageProps", {})
        state = page_props.get("state", {})
        data = state.get("data", {})
        
        if not data:
            return None
        
        # Extract track info
        entity = data.get("entity")
        if not entity:
            return None
        
        metadata = {
            "title": entity.get("name"),
            "duration_ms": None,
            "cover": None,
            "artists": [],
        }
        
        # Extract duration - could be direct ms or in a dict
        duration = entity.get("duration")
        if duration:
            if isinstance(duration, dict):
                metadata["duration_ms"] = duration.get("totalMilliseconds")
            elif isinstance(duration, int):
                metadata["duration_ms"] = duration
        
        # Extract artists - try multiple possible paths
        artists = entity.get("artists")
        if artists:
            if isinstance(artists, dict):
                # Try items path
                if "items" in artists:
                    artists = artists["items"]
                else:
                    # Try direct list from dict values
                    artists = list(artists.values()) if artists else []
            
            if isinstance(artists, list):
                for artist_item in artists:
                    if isinstance(artist_item, dict):
                        # Try profile.name path
                        profile = artist_item.get("profile", {})
                        name = profile.get("name")
                        if name:
                            metadata["artists"].append(name)
                        # Try direct name
                        elif "name" in artist_item:
                            metadata["artists"].append(artist_item["name"])
                    elif isinstance(artist_item, str):
                        metadata["artists"].append(artist_item)
        
        # Filter out None/empty values
        metadata["artists"] = [a for a in metadata["artists"] if a and isinstance(a, str)]
        
        # Log if no artists found
        if not metadata["artists"]:
            logger.warning("No artists extracted from entity artists field: %s", entity.get("artists"))
        
        # Extract cover art
        cover_art = entity.get("coverArt", {})
        if isinstance(cover_art, dict):
            sources = cover_art.get("sources")
            if sources:
                # Get the largest available cover
                largest = max(sources, key=lambda x: x.get("width", 0) or x.get("height", 0))
                metadata["cover"] = largest.get("url")
        
        return metadata
    except Exception as exc:
        logger.error("Error extracting track metadata: %s", exc)
        return None


def extract_playlist_metadata(next_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Extract playlist/album metadata from __NEXT_DATA__."""
    try:
        props = next_data.get("props", {})
        page_props = props.get("pageProps", {})
        state = page_props.get("state", {})
        data = state.get("data", {})
        
        if not data:
            return None
        
        entity = data.get("entity")
        if not entity:
            return None
        
        # For albums/playlist, get track list
        tracks = []
        track_items = entity.get("tracks", {}).get("items", [])
        
        for item in track_items[:MAX_PLAYLIST_ITEMS]:
            track = item.get("item", {})
            if track:
                artists_raw = track.get("artists", {}).get("items", [])
                artists = [a.get("profile", {}).get("name") for a in artists_raw if isinstance(a, dict)]
                artists = [a for a in artists if a and isinstance(a, str)]
                
                # Extract duration - could be direct ms or in a dict
                duration = track.get("duration")
                duration_ms = None
                if duration:
                    if isinstance(duration, dict):
                        duration_ms = duration.get("totalMilliseconds")
                    elif isinstance(duration, int):
                        duration_ms = duration
                
                track_data = {
                    "title": track.get("name"),
                    "duration_ms": duration_ms,
                    "artists": artists,
                }
                tracks.append(track_data)
        
        return {
            "name": entity.get("name"),
            "tracks": tracks,
        }
    except Exception as exc:
        logger.error("Error extracting playlist metadata: %s", exc)
        return None


async def get_spotify_oembed_metadata(url: str) -> Optional[Dict[str, Any]]:
    """Fallback: Get Spotify metadata from OEmbed endpoint."""
    try:
        oembed_url = f"https://open.spotify.com/oembed?url={quote(url)}"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            async with session.get(oembed_url) as response:
                if response.status != 200:
                    return None
                data = await response.json()
                title = data.get("title")
                # Try to extract artist from title if it's in "Artist - Title" format
                artists = []
                if title and " - " in title:
                    parts = title.split(" - ", 1)
                    if len(parts) == 2:
                        artists = [parts[0].strip()]
                        title = parts[1].strip()
                return {
                    "title": title,
                    "cover": data.get("thumbnail_url"),
                    "artists": artists,
                    "duration_ms": None,
                }
    except Exception as exc:
        logger.error("Error getting Spotify OEmbed fallback: %s", exc)
        return None


async def get_spotify_metadata(spotify_type: str, spotify_id: str, url: str) -> Optional[Dict[str, Any]]:
    """
    Get Spotify metadata using __NEXT_DATA__ from embed page.
    Returns dict with: title, artists, duration_ms, cover for tracks
    or name, tracks for playlists.
    """
    source = "cache"
    
    # Check cache first
    if CACHE_ENABLED:
        cache_mgr = get_cache_manager()
        cache_key = f"spotify:{spotify_type}:{spotify_id}"
        cached = await cache_mgr.get_metadata(cache_key)
        if cached:
            logger.debug("Using cached Spotify metadata for %s:%s", spotify_type, spotify_id)
            return cached
    
    # Fetch from embed page
    next_data = await fetch_spotify_embed_data(spotify_type, spotify_id)
    
    # Extract metadata based on type
    if next_data:
        if spotify_type == "track":
            metadata = extract_track_metadata(next_data)
            source = "embed"
        elif spotify_type in ("album", "playlist"):
            metadata = extract_playlist_metadata(next_data)
            source = "embed"
        else:
            logger.error("Unsupported Spotify type: %s", spotify_type)
            metadata = None
    else:
        metadata = None
    
    # Fallback to OEmbed if __NEXT_DATA__ fails
    if not metadata and spotify_type == "track":
        logger.info("__NEXT_DATA__ extraction failed, falling back to OEmbed")
        metadata = await get_spotify_oembed_metadata(url)
        source = "oembed"
    
    if not metadata:
        return None
    
    # Log extracted metadata
    if spotify_type == "track":
        artists = metadata.get("artists", [])
        artists_clean = [a for a in artists if a and isinstance(a, str)]
        artists_str = ", ".join(artists_clean)
        logger.info(
            "Spotify metadata extracted (source=%s): title='%s', artists='%s', duration_ms=%s",
            source,
            metadata.get("title"),
            artists_str,
            metadata.get("duration_ms"),
        )
    
    # Cache the result
    if CACHE_ENABLED:
        cache_mgr = get_cache_manager()
        cache_key = f"spotify:{spotify_type}:{spotify_id}"
        await cache_mgr.set_metadata(cache_key, metadata)
    
    return metadata


def calculate_title_similarity(title1: str, title2: str) -> float:
    """Calculate similarity between two titles (0-1 scale)."""
    title1_lower = title1.lower()
    title2_lower = title2.lower()

    # Direct match
    if title1_lower == title2_lower:
        return 1.0

    # Check if one contains the other
    if title1_lower in title2_lower or title2_lower in title1_lower:
        return 0.8

    # Simple word overlap
    words1 = set(re.findall(r'\w+', title1_lower))
    words2 = set(re.findall(r'\w+', title2_lower))

    if not words1 or not words2:
        return 0.0

    overlap = len(words1 & words2)
    total = len(words1 | words2)
    return overlap / total if total > 0 else 0.0


def score_youtube_candidate(
    youtube_title: str,
    youtube_channel: str,
    youtube_duration: Optional[int],
    target_title: str,
    target_artists: List[str],
    target_duration_ms: Optional[int],
) -> float:
    """
    Score a YouTube candidate (0-100 scale).
    Higher score = better match.
    """
    score = 0.0

    # Title similarity (40 points max)
    title_sim = calculate_title_similarity(youtube_title, target_title)
    score += title_sim * 40

    # Artist/channel match (30 points max) - REQUIRE artist presence
    if target_artists:
        channel_lower = youtube_channel.lower()
        title_lower = youtube_title.lower()
        haystack = f"{title_lower} {channel_lower}"

        # Count how many target artists appear in the candidate.
        # Collaboration tracks (e.g. "Young Thug, Future - No Cap") can match
        # multiple artists across title/channel, so give a bonus for each match.
        matched_artists = 0
        for artist in target_artists:
            if artist and isinstance(artist, str):
                artist_lower = artist.lower().strip()
                if artist_lower and artist_lower in haystack:
                    matched_artists += 1

        if matched_artists > 0:
            # Base artist match (30 points), plus a small bonus per extra artist
            # matched so collab matches outrank single-artist matches.
            score += 30 + min(matched_artists - 1, 3) * 5
        else:
            # HEAVY PENALTY if no target artist is found anywhere.
            # Guards against empty channels (flat_playlist candidates return
            # channel=""), which previously granted false match points because
            # "" is a substring of every string.
            score -= 50

    # Duration proximity (30 points max)
    if target_duration_ms and youtube_duration:
        target_duration_sec = target_duration_ms / 1000
        duration_diff = abs(target_duration_sec - youtube_duration)
        # Allow up to 10 seconds difference
        if duration_diff <= 10:
            score += 30 - (duration_diff * 3)
        elif duration_diff <= 30:
            score += 15
        # Penalize very different durations
        elif duration_diff > 120:
            score -= 20

    # Penalize obvious mismatches in title (unless in original title)
    mismatch_keywords = ["live", "karaoke", "slowed", "reverb", "8d", "nightcore", "remix", "cover"]
    target_lower = target_title.lower()
    for keyword in mismatch_keywords:
        if keyword not in target_lower and keyword in youtube_title.lower():
            score -= 10

    return max(0, score)


async def find_best_youtube_match(
    target_title: str,
    target_artists: List[str],
    target_duration_ms: Optional[int],
) -> Optional[str]:
    """Search YouTube and return the best matching video URL."""
    if target_artists:
        # Use up to 2 artists in the query so collaboration tracks like
        # "Young Thug, Future - No Cap" surface candidates from either artist.
        query = f"{' '.join(target_artists[:2])} {target_title}"
    else:
        query = f"{target_title} official audio"

    logger.info("Searching YouTube for: %s", query)

    opts = build_ytdlp_opts(
        skip_download=True,
        dump_json=True,
    )

    # Search YouTube with more results
    search_url = f"ytsearch5:{query}"
    success, error, info = await run_ytdlp_in_process(search_url, opts)

    if not success or not info:
        logger.error("YouTube search failed: %s", error)
        return None

    entries = info.get("entries", [])
    if not entries:
        logger.info("No YouTube search results found")
        return None

    logger.info("Found %d YouTube results, scoring them", len(entries))

    # Score each candidate
    best_score = -1.0
    best_url = None

    for idx, entry in enumerate(entries):
        yt_title = entry.get("title") or entry.get("fulltitle") or ""
        yt_channel = entry.get("channel") or entry.get("uploader") or ""
        yt_duration = entry.get("duration")
        yt_url = entry.get("url") or entry.get("webpage_url")

        score = score_youtube_candidate(
            yt_title,
            yt_channel,
            yt_duration,
            target_title,
            target_artists,
            target_duration_ms,
        )

        logger.info(
            "Candidate %d: title='%s', channel='%s', duration=%s, score=%.1f, url=%s",
            idx + 1,
            yt_title,
            yt_channel,
            yt_duration,
            score,
            yt_url,
        )

        if score > best_score:
            best_score = score
            best_url = yt_url

    if best_url:
        logger.info("Best match: score=%.1f, url=%s", best_score, best_url)
    else:
        logger.info("No candidate scored above threshold")

    return best_url


async def resolve_spotify_track(url: str) -> Optional[Dict[str, Any]]:
    """
    Resolve a Spotify track URL to YouTube URL with enriched metadata.
    Returns dict with: youtube_url, title, artists, duration_ms, cover
    """
    # Extract type and ID from URL
    match = re.search(r'/(track|album|playlist)/([a-zA-Z0-9]+)', url)
    if not match:
        logger.error("Could not parse Spotify URL")
        return None

    spotify_type = match.group(1)
    spotify_id = match.group(2)
    
    logger.info("Resolving Spotify %s: %s", spotify_type, spotify_id)

    # Get metadata from __NEXT_DATA__ (with OEmbed fallback)
    metadata = await get_spotify_metadata(spotify_type, spotify_id, url)
    
    if not metadata:
        logger.error("Could not get Spotify metadata")
        return None
    
    if spotify_type == "track":
        # Filter out None values from artists
        artists = [a for a in metadata.get("artists", []) if a and isinstance(a, str)]
        
        # Find best YouTube match
        youtube_url = await find_best_youtube_match(
            metadata.get("title", ""),
            artists,
            metadata.get("duration_ms"),
        )
        
        if not youtube_url:
            return None
        
        return {
            "youtube_url": youtube_url,
            "title": metadata.get("title"),
            "artists": artists,
            "duration_ms": metadata.get("duration_ms"),
            "cover": metadata.get("cover"),
        }
    else:
        # For playlists/albums, return metadata for handling by caller
        return metadata
