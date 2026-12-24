"""Caching system for download results to avoid redundant downloads."""

import asyncio
import hashlib
import json
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from config import logger


@dataclass
class CacheEntry:
    """Represents a cached download result."""
    url: str
    file_path: Optional[Path]
    metadata: Dict[str, Any]
    timestamp: float
    expiry: float


@dataclass
class MetadataEntry:
    """Represents a cached metadata result (info_dict from yt-dlp)."""
    url: str
    info_dict: Dict[str, Any]
    timestamp: float
    expiry: float


@dataclass
class FileIdEntry:
    """Represents a cached Telegram file_id."""
    normalized_url: str
    file_id: str
    media_type: str
    quality: Optional[int]
    timestamp: float
    expiry: float
    title: Optional[str] = None
    performer: Optional[str] = None
    duration: Optional[int] = None
    cover_url: Optional[str] = None


class CacheManager:
    """Manages caching of download results and metadata."""

    def __init__(self, cache_ttl: int = 3600, metadata_ttl: int = 300, file_id_ttl: int = 86400, file_id_cache_file: Optional[Path] = None):
        """
        Initialize cache manager.
        
        Args:
            cache_ttl: Time-to-live for download cache entries in seconds (default 1 hour)
            metadata_ttl: Time-to-live for metadata cache entries in seconds (default 5 minutes)
            file_id_ttl: Time-to-live for Telegram file_id cache entries in seconds (default 24 hours)
            file_id_cache_file: Optional path to persist file_id cache on disk
        """
        self._cache: Dict[str, CacheEntry] = {}
        self._metadata_cache: Dict[str, MetadataEntry] = {}
        self._file_id_cache: Dict[str, FileIdEntry] = {}
        self._lock = asyncio.Lock()
        self._cache_ttl = cache_ttl
        self._metadata_ttl = metadata_ttl
        self._file_id_ttl = file_id_ttl
        self._cleanup_task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._file_id_cache_file = file_id_cache_file or Path("cache_manager.json")
        
        # Load file_id cache from disk if file exists (synchronous in __init__)
        self._load_file_id_cache()

    def _generate_key(self, url: str, quality: Optional[int] = None, media_type: str = "video") -> str:
        """Generate unique cache key from URL and parameters."""
        key_data = f"{url}:{quality}:{media_type}"
        return hashlib.sha256(key_data.encode()).hexdigest()[:16]

    def _generate_metadata_key(self, url: str) -> str:
        """Generate unique cache key for metadata."""
        return hashlib.sha256(url.encode()).hexdigest()[:16]

    async def get(
        self,
        url: str,
        quality: Optional[int] = None,
        media_type: str = "video"
    ) -> Optional[CacheEntry]:
        """
        Retrieve cached entry if valid.
        
        Args:
            url: Download URL
            quality: Video quality (if applicable)
            media_type: Type of media (video, audio, etc.)
        
        Returns:
            CacheEntry if found and valid, None otherwise
        """
        async with self._lock:
            key = self._generate_key(url, quality, media_type)
            entry = self._cache.get(key)

            if entry is None:
                return None

            # Check if entry has expired
            if time.time() > entry.expiry:
                logger.info("Cache entry expired for key %s", key)
                del self._cache[key]
                return None

            # Check if cached file still exists
            if entry.file_path and not entry.file_path.exists():
                logger.warning("Cached file no longer exists: %s", entry.file_path)
                del self._cache[key]
                return None

            logger.info("Cache hit for URL: %s (quality=%s, type=%s)", url, quality, media_type)
            return entry

    async def set(
        self,
        url: str,
        file_path: Optional[Path],
        metadata: Optional[Dict[str, Any]] = None,
        quality: Optional[int] = None,
        media_type: str = "video",
        ttl: Optional[int] = None,
    ) -> None:
        """
        Store download result in cache.
        
        Args:
            url: Download URL
            file_path: Path to downloaded file
            metadata: Additional metadata about the download
            quality: Video quality (if applicable)
            media_type: Type of media
            ttl: Custom TTL for this entry (overrides default)
        """
        async with self._lock:
            key = self._generate_key(url, quality, media_type)
            expiry_time = time.time() + (ttl or self._cache_ttl)
            
            entry = CacheEntry(
                url=url,
                file_path=file_path,
                metadata=metadata or {},
                timestamp=time.time(),
                expiry=expiry_time,
            )
            
            self._cache[key] = entry
            logger.info(
                "Cached result for URL: %s (quality=%s, type=%s, expires in %ds)",
                url, quality, media_type, ttl or self._cache_ttl
            )

    async def invalidate(
        self,
        url: str,
        quality: Optional[int] = None,
        media_type: str = "video"
    ) -> None:
        """Remove entry from cache."""
        async with self._lock:
            key = self._generate_key(url, quality, media_type)
            if key in self._cache:
                del self._cache[key]
                logger.info("Invalidated cache for URL: %s", url)

    async def clear_expired(self) -> int:
        """Remove all expired entries from cache."""
        expired_file_id_keys = []
        
        async with self._lock:
            current_time = time.time()
            expired_keys = [
                key for key, entry in self._cache.items()
                if current_time > entry.expiry or (entry.file_path and not entry.file_path.exists())
            ]
            
            for key in expired_keys:
                del self._cache[key]
            
            expired_metadata_keys = [
                key for key, entry in self._metadata_cache.items()
                if current_time > entry.expiry
            ]
            
            for key in expired_metadata_keys:
                del self._metadata_cache[key]
            
            expired_file_id_keys = [
                key for key, entry in self._file_id_cache.items()
                if current_time > entry.expiry
            ]
            
            for key in expired_file_id_keys:
                del self._file_id_cache[key]
            
            total_expired = len(expired_keys) + len(expired_metadata_keys) + len(expired_file_id_keys)
            if total_expired:
                logger.info("Cleared %d expired cache entries (%d downloads, %d metadata, %d file_ids)",
                           total_expired, len(expired_keys), len(expired_metadata_keys), len(expired_file_id_keys))
        
        # Save to disk after releasing lock
        if expired_file_id_keys:
            await self._save_file_id_cache()
        
        return total_expired

    async def start_cleanup(self, interval: int = 600) -> None:
        """Start background task to periodically clean expired entries."""
        self._cleanup_task = asyncio.create_task(self._cleanup_loop(interval))
        logger.info("Cache cleanup task started (interval: %ds)", interval)

    async def stop_cleanup(self) -> None:
        """Stop the cleanup background task."""
        self._stop_event.set()
        if self._cleanup_task:
            await self._cleanup_task
        logger.info("Cache cleanup task stopped")

    async def _cleanup_loop(self, interval: int) -> None:
        """Background task to periodically clean cache."""
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                await self.clear_expired()
            else:
                break

    async def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        async with self._lock:
            total_entries = len(self._cache)
            valid_entries = sum(
                1 for entry in self._cache.values()
                if time.time() <= entry.expiry and (not entry.file_path or entry.file_path.exists())
            )
            
            total_metadata = len(self._metadata_cache)
            valid_metadata = sum(
                1 for entry in self._metadata_cache.values()
                if time.time() <= entry.expiry
            )
            
            total_file_ids = len(self._file_id_cache)
            valid_file_ids = sum(
                1 for entry in self._file_id_cache.values()
                if time.time() <= entry.expiry
            )
            
            return {
                "total_entries": total_entries,
                "valid_entries": valid_entries,
                "expired_entries": total_entries - valid_entries,
                "total_metadata": total_metadata,
                "valid_metadata": valid_metadata,
                "expired_metadata": total_metadata - valid_metadata,
                "total_file_ids": total_file_ids,
                "valid_file_ids": valid_file_ids,
                "expired_file_ids": total_file_ids - valid_file_ids,
            }

    async def get_metadata(self, url: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve cached metadata if valid.
        
        Args:
            url: URL to get metadata for
        
        Returns:
            info_dict if found and valid, None otherwise
        """
        async with self._lock:
            key = self._generate_metadata_key(url)
            entry = self._metadata_cache.get(key)

            if entry is None:
                return None

            # Check if entry has expired
            if time.time() > entry.expiry:
                logger.debug("Metadata cache entry expired for URL: %s", url)
                del self._metadata_cache[key]
                return None

            logger.debug("Metadata cache hit for URL: %s", url)
            return entry.info_dict

    async def set_metadata(self, url: str, info_dict: Dict[str, Any], ttl: Optional[int] = None) -> None:
        """
        Store metadata in cache.
        
        Args:
            url: URL
            info_dict: Metadata from yt-dlp
            ttl: Custom TTL for this entry (overrides default)
        """
        async with self._lock:
            key = self._generate_metadata_key(url)
            expiry_time = time.time() + (ttl or self._metadata_ttl)
            
            entry = MetadataEntry(
                url=url,
                info_dict=info_dict,
                timestamp=time.time(),
                expiry=expiry_time,
            )
            
            self._metadata_cache[key] = entry
            logger.debug(
                "Cached metadata for URL: %s (expires in %ds)",
                url, ttl or self._metadata_ttl
            )

    async def invalidate_metadata(self, url: str) -> None:
        """Remove metadata entry from cache."""
        async with self._lock:
            key = self._generate_metadata_key(url)
            if key in self._metadata_cache:
                del self._metadata_cache[key]
                logger.debug("Invalidated metadata cache for URL: %s", url)

    def _generate_file_id_key(self, normalized_url: str, media_type: str, quality: Optional[int] = None) -> str:
        """Generate unique cache key for Telegram file_id."""
        key_data = f"{normalized_url}:{media_type}:{quality}"
        return hashlib.sha256(key_data.encode()).hexdigest()[:16]

    def _load_file_id_cache(self) -> None:
        """Load file_id cache from disk."""
        try:
            if not self._file_id_cache_file.exists():
                return
            
            with open(self._file_id_cache_file, "r") as f:
                data = json.load(f)
            
            current_time = time.time()
            loaded_count = 0
            
            for key, entry_data in data.items():
                expiry = entry_data.get("expiry", 0)
                if current_time < expiry:
                    # Validate entry_data has required fields
                    if all(k in entry_data for k in ["normalized_url", "file_id", "media_type", "timestamp", "expiry"]):
                        self._file_id_cache[key] = FileIdEntry(**entry_data)
                        loaded_count += 1
            
            if loaded_count > 0:
                logger.info("Loaded %d file_id cache entries from disk", loaded_count)
        except (json.JSONDecodeError, IOError, TypeError, Exception) as exc:
            logger.warning("Failed to load file_id cache from disk: %s", exc)

    async def _save_file_id_cache(self) -> None:
        """Save file_id cache to disk using atomic write (offloaded from event loop)."""
        try:
            data = {}
            for key, entry in self._file_id_cache.items():
                data[key] = asdict(entry)
            
            # Offload file I/O to thread pool
            await asyncio.to_thread(self._write_file_id_cache_atomic, data)
            
            logger.debug("Saved %d file_id cache entries to disk", len(data))
        except (IOError, Exception) as exc:
            logger.warning("Failed to save file_id cache to disk: %s", exc)

    def _write_file_id_cache_atomic(self, data: Dict[str, Any]) -> None:
        """
        Write file_id cache to disk atomically using temp file.
        
        This runs in a thread pool via asyncio.to_thread.
        """
        # Write to temp file in same directory
        temp_file = self._file_id_cache_file.with_suffix(".tmp")
        try:
            with open(temp_file, "w") as f:
                json.dump(data, f, indent=2)
            
            # Atomic rename (works on Unix and Windows)
            temp_file.replace(self._file_id_cache_file)
        except Exception as exc:
            # Clean up temp file on failure
            if temp_file.exists():
                temp_file.unlink(missing_ok=True)
            raise exc

    async def get_file_id(self, normalized_url: str, media_type: str, quality: Optional[int] = None) -> Optional[str]:
        """
        Retrieve cached Telegram file_id if valid.
        
        Args:
            normalized_url: Normalized URL
            media_type: Type of media (video, audio, etc.)
            quality: Video quality (if applicable)
        
        Returns:
            file_id if found and valid, None otherwise
        """
        expired = False
        file_id = None
        
        async with self._lock:
            key = self._generate_file_id_key(normalized_url, media_type, quality)
            entry = self._file_id_cache.get(key)

            if entry is None:
                return None

            # Check if entry has expired
            if time.time() > entry.expiry:
                logger.debug("File ID cache entry expired for key %s", key)
                del self._file_id_cache[key]
                expired = True
            else:
                logger.debug("File ID cache hit for URL: %s (type=%s, quality=%s)", normalized_url, media_type, quality)
                file_id = entry.file_id
        
        # Save to disk after releasing lock if expired
        if expired:
            await self._save_file_id_cache()
        
        return file_id

    async def set_file_id(
        self,
        normalized_url: str,
        file_id: str,
        media_type: str,
        quality: Optional[int] = None,
        ttl: Optional[int] = None,
        title: Optional[str] = None,
        performer: Optional[str] = None,
        duration: Optional[int] = None,
        cover_url: Optional[str] = None,
    ) -> None:
        """
        Store Telegram file_id in cache.
        
        Args:
            normalized_url: Normalized URL
            file_id: Telegram file_id
            media_type: Type of media
            quality: Video quality (if applicable)
            ttl: Custom TTL for this entry (overrides default)
            title: Video title (optional)
            performer: Performer name (optional)
            duration: Video duration in seconds (optional)
            cover_url: Cover image URL (optional)
        """
        async with self._lock:
            key = self._generate_file_id_key(normalized_url, media_type, quality)
            expiry_time = time.time() + (ttl or self._file_id_ttl)
            
            entry = FileIdEntry(
                normalized_url=normalized_url,
                file_id=file_id,
                media_type=media_type,
                quality=quality,
                timestamp=time.time(),
                expiry=expiry_time,
                title=title,
                performer=performer,
                duration=duration,
                cover_url=cover_url,
            )
            
            self._file_id_cache[key] = entry
            logger.debug(
                "Cached file_id for URL: %s (type=%s, quality=%s, expires in %ds)",
                normalized_url, media_type, quality, ttl or self._file_id_ttl
            )
            
            # Save to disk (offloaded to thread pool)
            await self._save_file_id_cache()

    async def search_file_ids(self, query: str, limit: int = 20) -> list[tuple[str, FileIdEntry]]:
        """
        Search cached file_id entries by title/performer.
        
        Args:
            query: Search query (blank returns newest entries)
            limit: Maximum number of entries to return
        
        Returns:
            List of (cache_key, entry) tuples, newest first
        """
        async with self._lock:
            entries = [
                (key, entry)
                for key, entry in self._file_id_cache.items()
                if entry.expiry > time.time() and entry.title
            ]
        
        entries.sort(key=lambda item: item[1].timestamp, reverse=True)
        
        if not query.strip():
            return entries[:limit]
        
        words = query.lower().split()
        results = []
        for key, entry in entries:
            haystack = f"{entry.performer or ''} {entry.title or ''}".lower()
            if all(word in haystack for word in words):
                results.append((key, entry))
                if len(results) >= limit:
                    break
        
        return results


# Global cache manager instance
_cache_manager: Optional[CacheManager] = None


def get_cache_manager(cache_ttl: int = 3600, metadata_ttl: int = 300, file_id_ttl: int = 86400, file_id_cache_file: Optional[Path] = None) -> CacheManager:
    """Get or create the global cache manager instance."""
    global _cache_manager
    if _cache_manager is None:
        _cache_manager = CacheManager(cache_ttl, metadata_ttl, file_id_ttl, file_id_cache_file)
    return _cache_manager
