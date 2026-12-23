"""Tests for ytdlp_helper module."""

import pytest

from ytdlp_helper import build_ytdlp_opts


def test_ytdlp_opts_builder_no_ignoreerrors():
    """Test that ignoreerrors is not set by default."""
    opts = build_ytdlp_opts()
    assert "ignoreerrors" not in opts or opts.get("ignoreerrors") is not True


def test_ytdlp_opts_builder_no_nocheckcertificate():
    """Test that nocheckcertificate is not set by default."""
    opts = build_ytdlp_opts()
    assert "nocheckcertificate" not in opts or opts.get("nocheckcertificate") is not True


def test_ytdlp_opts_builder_writethumbnail_with_embed():
    """Test that writethumbnail is set when embed_thumbnail is True."""
    opts = build_ytdlp_opts(embed_thumbnail=True, extract_audio=True)
    assert opts.get("writethumbnail") is True
    assert any(pp.get("key") == "FFmpegEmbedThumbnail" for pp in opts.get("postprocessors", []))


def test_ytdlp_opts_builder_thumbnail_convertor():
    """Test that FFmpegThumbnailsConvertor is added when embed_thumbnail is True."""
    opts = build_ytdlp_opts(embed_thumbnail=True, extract_audio=True)
    postprocessors = opts.get("postprocessors", [])
    # Check for thumbnail convertor (converts to JPG)
    assert any(pp.get("key") == "FFmpegThumbnailsConvertor" for pp in postprocessors)
    # Check format is set to jpg
    thumb_conv = next((pp for pp in postprocessors if pp.get("key") == "FFmpegThumbnailsConvertor"), None)
    assert thumb_conv is not None
    assert thumb_conv.get("format") == "jpg"


def test_ytdlp_opts_builder_metadata_postprocessor():
    """Test that FFmpegMetadata is added when add_metadata is True."""
    opts = build_ytdlp_opts(add_metadata=True, extract_audio=True)
    postprocessors = opts.get("postprocessors", [])
    assert any(pp.get("key") == "FFmpegMetadata" for pp in postprocessors)


def test_ytdlp_opts_builder_all_audio_postprocessors():
    """Test that all audio postprocessors are added when enabled."""
    opts = build_ytdlp_opts(embed_thumbnail=True, add_metadata=True, extract_audio=True)
    postprocessors = opts.get("postprocessors", [])
    keys = [pp.get("key") for pp in postprocessors]
    assert "FFmpegExtractAudio" in keys
    assert "FFmpegThumbnailsConvertor" in keys
    assert "FFmpegEmbedThumbnail" in keys
    assert "FFmpegMetadata" in keys


def test_ytdlp_opts_builder_default_audio_format():
    """Test that default audio format is m4a."""
    opts = build_ytdlp_opts(extract_audio=True)
    postprocessors = opts.get("postprocessors", [])
    audio_pp = next((pp for pp in postprocessors if pp.get("key") == "FFmpegExtractAudio"), None)
    assert audio_pp is not None
    assert audio_pp.get("preferredcodec") == "m4a"


def test_ytdlp_opts_builder_no_writethumbnail_without_embed():
    """Test that writethumbnail is not set when embed_thumbnail is False."""
    opts = build_ytdlp_opts(embed_thumbnail=False, extract_audio=True)
    assert opts.get("writethumbnail") is not True


def test_ytdlp_opts_builder_progress_hooks():
    """Test that progress_hooks can be set in opts."""
    # The builder doesn't set progress_hooks by default
    # but the downloader should add them before creating YoutubeDL
    opts = build_ytdlp_opts()
    assert "progress_hooks" not in opts  # Builder leaves it unset
