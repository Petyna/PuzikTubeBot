"""Tests for cache manager."""

import json
import pytest

from cache_manager import CacheManager, FileIdEntry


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
async def test_cache_manager_set_get(tmp_path):
    """Test basic cache set and get operations."""
    cache_mgr = CacheManager(cache_ttl=10)
    from pathlib import Path

    test_file = tmp_path / "test.mp4"
    test_file.write_bytes(b"\x00")

    # Set a cache entry
    await cache_mgr.set(
        "https://example.com/video",
        test_file,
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
async def test_cache_manager_expiration(tmp_path):
    """Test cache entry expiration."""
    cache_mgr = CacheManager(cache_ttl=1)  # 1 second TTL
    from pathlib import Path
    import time

    test_file = tmp_path / "test.mp4"
    test_file.write_bytes(b"\x00")

    # Set a cache entry
    await cache_mgr.set(
        "https://example.com/video",
        test_file,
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


@pytest.mark.asyncio
async def test_search_file_ids_empty_query_returns_newest_first(tmp_path):
    """Test search with blank query returns newest entries."""
    cache_file = tmp_path / "test_cache.json"
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    await cache_mgr.set_file_id(
        "https://example.com/video1", "ID1", "video", 1080,
        title="Old Video", performer="Old Performer"
    )
    await cache_mgr.set_file_id(
        "https://example.com/video2", "ID2", "video", 1080,
        title="New Video", performer="New Performer"
    )
    
    results = await cache_mgr.search_file_ids("")
    assert len(results) == 2
    # Newest first
    assert results[0][1].title == "New Video"
    assert results[1][1].title == "Old Video"
    
    # Clean up
    cache_file.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_search_file_ids_match(tmp_path):
    """Test search matches title and performer."""
    cache_file = tmp_path / "test_cache.json"
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    await cache_mgr.set_file_id(
        "https://example.com/video1", "ID1", "video", 1080,
        title="Happy Birthday", performer="John Doe"
    )
    await cache_mgr.set_file_id(
        "https://example.com/video2", "ID2", "video", 1080,
        title="Vacation Trip", performer="Jane Smith"
    )
    
    # Match by performer
    results = await cache_mgr.search_file_ids("john")
    assert len(results) == 1
    assert results[0][1].title == "Happy Birthday"
    
    # Match by title
    results = await cache_mgr.search_file_ids("trip")
    assert len(results) == 1
    assert results[0][1].performer == "Jane Smith"
    
    # Multiple words must all match
    results = await cache_mgr.search_file_ids("john doe happy")
    assert len(results) == 1
    
    # Clean up
    cache_file.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_search_file_ids_skips_expired_and_no_title(tmp_path):
    """Test search skips expired entries and entries without title."""
    cache_file = tmp_path / "test_cache.json"
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    # Entry with title
    await cache_mgr.set_file_id(
        "https://example.com/video1", "ID1", "video", 1080,
        title="Good Video"
    )
    
    # Entry without title (directly inject)
    import time
    
    cache_mgr._file_id_cache["no_title"] = FileIdEntry(
        normalized_url="https://example.com/video2",
        file_id="ID2",
        media_type="video",
        quality=1080,
        timestamp=time.time(),
        expiry=time.time() + 10,
        title=None,
    )
    
    # Entry with title but expired
    cache_mgr._file_id_cache["expired"] = FileIdEntry(
        normalized_url="https://example.com/video3",
        file_id="ID3",
        media_type="video",
        quality=1080,
        timestamp=time.time(),
        expiry=time.time() - 5,  # Expired
        title="Expired Video",
    )
    
    results = await cache_mgr.search_file_ids("")
    assert len(results) == 1
    assert results[0][1].title == "Good Video"
    
    # Clean up
    cache_file.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_set_file_id_stores_metadata(tmp_path):
    """Test set_file_id stores metadata fields."""
    cache_file = tmp_path / "test_cache.json"
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    await cache_mgr.set_file_id(
        "https://example.com/video",
        "BAADBAADxQADAAI",
        "video",
        1080,
        title="Test Video",
        performer="Test Performer",
        duration=123,
        cover_url="https://example.com/cover.jpg",
    )
    
    # Verify persisted data
    with open(cache_file, "r") as f:
        data = json.load(f)
    
    entry_data = list(data.values())[0]
    assert entry_data["title"] == "Test Video"
    assert entry_data["performer"] == "Test Performer"
    assert entry_data["duration"] == 123
    assert entry_data["cover_url"] == "https://example.com/cover.jpg"
    
    # Clean up
    cache_file.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_file_id_entry_backward_compat(tmp_path):
    """Test FileIdEntry loads old JSON without new fields."""
    import time
    
    cache_file = tmp_path / "test_cache.json"
    
    # Write old-format entry (no title/performer/duration/cover_url)
    old_data = {
        "old_key": {
            "normalized_url": "https://example.com/old",
            "file_id": "OLDID",
            "media_type": "video",
            "quality": 720,
            "timestamp": time.time(),
            "expiry": time.time() + 100,
        }
    }
    
    with open(cache_file, "w") as f:
        json.dump(old_data, f)
    
    # Load with new CacheManager
    cache_mgr = CacheManager(file_id_ttl=10, file_id_cache_file=cache_file)
    
    # Should load without error and have None for new fields
    entry = cache_mgr._file_id_cache["old_key"]
    assert entry.file_id == "OLDID"
    assert entry.title is None
    assert entry.performer is None
    assert entry.duration is None
    assert entry.cover_url is None
    
    # Clean up
    cache_file.unlink(missing_ok=True)
