"""Tests for cache manager."""

import json
import pytest

from cache_manager import CacheManager


@pytest.mark.asyncio
async def test_cache_manager_generate_key():
    """Test cache key generation."""
    cache_mgr = CacheManager()
    key1 = cache_mgr._generate_key("https://example.com/video", 1080, "video")
    key2 = cache_mgr._generate_key("https://example.com/video", 1080, "video")
    key3 = cache_mgr._generate_key("https://example.com/video", 720, "video")
    key4 = cache_mgr._generate_key("https://example.com/video", 1080, "audio")
    
    # Same inputs should produce same key
    assert key1 == key2
    
    # Different quality should produce different key
    assert key1 != key3
    
    # Different media type should produce different key
    assert key1 != key4


@pytest.mark.asyncio
async def test_cache_manager_metadata_key():
    """Test metadata cache key generation."""
    cache_mgr = CacheManager()
    key1 = cache_mgr._generate_metadata_key("https://example.com/video")
    key2 = cache_mgr._generate_metadata_key("https://example.com/video")
    key3 = cache_mgr._generate_metadata_key("https://example.com/other")
    
    # Same URL should produce same key
    assert key1 == key2
    
    # Different URL should produce different key
    assert key1 != key3


@pytest.mark.asyncio
async def test_cache_manager_file_id_key():
    """Test file_id cache key generation."""
    cache_mgr = CacheManager()
    key1 = cache_mgr._generate_file_id_key("https://example.com/video", "video", 1080)
    key2 = cache_mgr._generate_file_id_key("https://example.com/video", "video", 1080)
    key3 = cache_mgr._generate_file_id_key("https://example.com/video", "video", 720)
    key4 = cache_mgr._generate_file_id_key("https://example.com/video", "audio", 1080)
    
    # Same inputs should produce same key
    assert key1 == key2
    
    # Different quality should produce different key
    assert key1 != key3
    
    # Different media type should produce different key
    assert key1 != key4


@pytest.mark.asyncio
async def test_cache_manager_set_get():
    """Test basic cache set and get operations."""
    cache_mgr = CacheManager(cache_ttl=10)
    from pathlib import Path
    
    # Set a cache entry
    await cache_mgr.set(
        "https://example.com/video",
        Path("/tmp/test.mp4"),
        {"title": "Test Video"},
        quality=1080,
        media_type="video"
    )
    
    # Get the cache entry
    entry = await cache_mgr.get("https://example.com/video", quality=1080, media_type="video")
    assert entry is not None
    assert entry.url == "https://example.com/video"
    assert entry.metadata["title"] == "Test Video"


@pytest.mark.asyncio
async def test_cache_manager_expiration():
    """Test cache entry expiration."""
    cache_mgr = CacheManager(cache_ttl=1)  # 1 second TTL
    from pathlib import Path
    import time
    
    # Set a cache entry
    await cache_mgr.set(
        "https://example.com/video",
        Path("/tmp/test.mp4"),
        {"title": "Test Video"},
        quality=1080,
        media_type="video"
    )
    
    # Should be available immediately
    entry = await cache_mgr.get("https://example.com/video", quality=1080, media_type="video")
    assert entry is not None
    
    # Wait for expiration
    time.sleep(1.5)
    
    # Should be expired
    entry = await cache_mgr.get("https://example.com/video", quality=1080, media_type="video")
    assert entry is None


@pytest.mark.asyncio
async def test_cache_manager_metadata_set_get():
    """Test metadata cache set and get operations."""
    cache_mgr = CacheManager(metadata_ttl=10)
    
    # Set metadata
    info_dict = {"title": "Test", "formats": [{"height": 1080}]}
    await cache_mgr.set_metadata("https://example.com/video", info_dict)
    
    # Get metadata
    cached = await cache_mgr.get_metadata("https://example.com/video")
    assert cached is not None
    assert cached["title"] == "Test"


@pytest.mark.asyncio
async def test_cache_manager_file_id_set_get():
    """Test file_id cache set and get operations."""
    cache_mgr = CacheManager(file_id_ttl=10)
    
    # Set file_id
    await cache_mgr.set_file_id("https://example.com/video", "BAADBAADxQADAAI", "video", 1080)
    
    # Get file_id
    file_id = await cache_mgr.get_file_id("https://example.com/video", "video", 1080)
    assert file_id == "BAADBAADxQADAAI"


@pytest.mark.asyncio
async def test_cache_manager_file_id_persistence(tmp_path):
    """Test file_id cache persistence to disk."""
    import time
    from pathlib import Path
    
    cache_file = tmp_path / "test_cache.json"
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    # Set file_id
    await cache_mgr.set_file_id("https://example.com/video", "BAADBAADxQADAAI", "video", 1080)
    
    # Verify file was created
    assert cache_file.exists()
    
    # Load from file
    with open(cache_file, "r") as f:
        data = json.load(f)
    
    # Verify data structure
    assert len(data) == 1
    entry_data = list(data.values())[0]
    assert entry_data["file_id"] == "BAADBAADxQADAAI"
    assert entry_data["normalized_url"] == "https://example.com/video"
    
    # Create new cache manager to test loading
    cache_mgr2 = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    # Should have loaded the entry
    file_id = await cache_mgr2.get_file_id("https://example.com/video", "video", 1080)
    assert file_id == "BAADBAADxQADAAI"
    
    # Clean up
    cache_file.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_cache_manager_file_id_persistence_respects_ttl(tmp_path):
    """Test that file_id persistence respects TTL on load."""
    import time
    from pathlib import Path
    
    cache_file = tmp_path / "test_cache.json"
    
    # Create a cache file with expired entry
    expired_data = {
        "test_key": {
            "normalized_url": "https://example.com/video",
            "file_id": "BAADBAADxQADAAI",
            "media_type": "video",
            "quality": 1080,
            "timestamp": time.time() - 100,
            "expiry": time.time() - 50  # Expired
        }
    }
    
    with open(cache_file, "w") as f:
        json.dump(expired_data, f)
    
    # Create cache manager - should not load expired entry
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    # Should not have the expired entry
    file_id = await cache_mgr.get_file_id("https://example.com/video", "video", 1080)
    assert file_id is None
    
    # Clean up
    cache_file.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_cache_manager_file_id_atomic_write(tmp_path):
    """Test that file_id cache uses atomic temp-file write."""
    import time
    from pathlib import Path
    
    cache_file = tmp_path / "test_cache.json"
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    # Set file_id (triggers async save)
    await cache_mgr.set_file_id("https://example.com/video", "BAADBAADxQADAAI", "video", 1080)
    
    # Verify file was created
    assert cache_file.exists()
    
    # Verify no temp file remains
    temp_file = cache_file.with_suffix(".tmp")
    assert not temp_file.exists()
    
    # Verify data is valid JSON
    with open(cache_file, "r") as f:
        data = json.load(f)
    
    assert len(data) == 1
    
    # Clean up
    cache_file.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_cache_manager_file_id_save_on_expiry(tmp_path):
    """Test that file_id cache saves when entries expire."""
    import time
    from pathlib import Path
    
    cache_file = tmp_path / "test_cache.json"
    cache_mgr = CacheManager(file_id_ttl=1, file_id_cache_file=cache_file)
    
    # Set file_id
    await cache_mgr.set_file_id("https://example.com/video", "BAADBAADxQADAAI", "video", 1080)
    
    # Verify file exists with entry
    with open(cache_file, "r") as f:
        data = json.load(f)
    assert len(data) == 1
    
    # Wait for expiry
    time.sleep(1.5)
    
    # Get should trigger save (removing expired entry)
    file_id = await cache_mgr.get_file_id("https://example.com/video", "video", 1080)
    assert file_id is None
    
    # Verify file was updated (entry removed)
    with open(cache_file, "r") as f:
        data = json.load(f)
    assert len(data) == 0
    
    # Clean up
    cache_file.unlink(missing_ok=True)
