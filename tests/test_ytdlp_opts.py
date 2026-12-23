"""Tests for ytdlp_helper to ensure only valid yt-dlp options are used."""

import pytest

from ytdlp_helper import build_ytdlp_opts


def test_build_ytdlp_opts_no_invalid_keys():
    """Test that build_ytdlp_opts doesn't leak wrapper parameter names."""
    # Valid yt-dlp keys
    valid_keys = {
        "quiet", "no_warnings", "extractor_retries", "fragment_retries",
        "retry_sleep", "force_ipv4", "geo_bypass", "user_agent",
        "http_headers", "proxy", "concurrent_fragment_downloads",
        "format", "outtmpl", "merge_output_format", "sleep_interval",
        "overwrites", "noplaylist", "playlistend", "max_filesize",
        "postprocessors", "writethumbnail", "skip_download",
        "dump_single_json", "flat_playlist", "cookiefile",
    }
    
    # Invalid keys that should NOT be in opts
    invalid_keys = {
        "extract_audio", "audio_format", "audio_quality", "embed_thumbnail",
        "add_metadata", "cookies_file", "use_cookies", "concurrent_fragments",
    }
    
    # Test with audio extraction
    opts = build_ytdlp_opts(
        extract_audio=True,
        audio_format="m4a",
        audio_quality="0",
        embed_thumbnail=True,
        add_metadata=True,
    )
    
    # Check no invalid keys are present
    for key in invalid_keys:
        assert key not in opts, f"Invalid key '{key}' found in opts"
    
    # Check postprocessors are correctly structured
    assert "postprocessors" in opts
    pp_keys = {pp.get("key") for pp in opts["postprocessors"]}
    assert "FFmpegExtractAudio" in pp_keys
    assert "FFmpegThumbnailsConvertor" in pp_keys
    # FFmpegEmbedThumbnail is removed due to errors
    assert "FFmpegEmbedThumbnail" not in pp_keys
    assert "FFmpegMetadata" in pp_keys


def test_build_ytdlp_opts_native_m4a_format():
    """Test that audio extraction prefers native M4A format."""
    opts = build_ytdlp_opts(extract_audio=True)
    
    # Should prefer native M4A to avoid re-encoding
    assert opts["format"] == "bestaudio[ext=m4a]/bestaudio/best"


def test_build_ytdlp_opts_cookies_file():
    """Test that cookies use 'cookiefile' key, not 'cookies_file'."""
    opts = build_ytdlp_opts(
        cookies_file="cookies.txt",
        use_cookies=True,
    )
    
    # Should use cookiefile (valid yt-dlp key)
    assert "cookiefile" in opts
    assert opts["cookiefile"] == "cookies.txt"
    
    # Should NOT have cookies_file (invalid wrapper key)
    assert "cookies_file" not in opts


def test_build_ytdlp_opts_concurrent_fragments():
    """Test that concurrent fragments uses correct key."""
    opts = build_ytdlp_opts(concurrent_fragments=4)
    
    # Should use concurrent_fragment_downloads (valid yt-dlp key)
    assert "concurrent_fragment_downloads" in opts
    assert opts["concurrent_fragment_downloads"] == 4
    
    # Should NOT have concurrent_fragments (invalid wrapper key)
    assert "concurrent_fragments" not in opts


def test_build_ytdlp_opts_no_audio_extraction():
    """Test opts without audio extraction."""
    opts = build_ytdlp_opts()
    
    # Should not have postprocessors when not extracting audio
    assert "postprocessors" not in opts or len(opts.get("postprocessors", [])) == 0


def test_build_ytdlp_opts_thumbnail_only():
    """Test opts with thumbnail but no audio extraction."""
    opts = build_ytdlp_opts(embed_thumbnail=True)
    
    # Should have writethumbnail but no postprocessors
    assert "writethumbnail" in opts
    assert opts["writethumbnail"] == True
    assert "postprocessors" not in opts or len(opts.get("postprocessors", [])) == 0
