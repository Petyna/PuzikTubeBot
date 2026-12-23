"""Tests for ytdlp_helper module."""

import pytest

from ytdlp_helper import _build_ytdlp_opts


def test_ytdlp_opts_builder_no_ignoreerrors():
    """Test that ignoreerrors is not set by default."""
    opts = _build_ytdlp_opts()
    assert "ignoreerrors" not in opts or opts.get("ignoreerrors") is not True


def test_ytdlp_opts_builder_no_nocheckcertificate():
    """Test that nocheckcertificate is not set by default."""
    opts = _build_ytdlp_opts()
    assert "nocheckcertificate" not in opts or opts.get("nocheckcertificate") is not True


def test_ytdlp_opts_builder_writethumbnail_with_embed():
    """Test that writethumbnail is set when embed_thumbnail is True."""
    opts = _build_ytdlp_opts(embed_thumbnail=True, extract_audio=True)
    assert opts.get("writethumbnail") is True
    assert any(pp.get("key") == "FFmpegEmbedThumbnail" for pp in opts.get("postprocessors", []))


def test_ytdlp_opts_builder_no_writethumbnail_without_embed():
    """Test that writethumbnail is not set when embed_thumbnail is False."""
    opts = _build_ytdlp_opts(embed_thumbnail=False, extract_audio=True)
    assert opts.get("writethumbnail") is not True


def test_ytdlp_opts_builder_progress_hooks():
    """Test that progress_hooks can be set in opts."""
    # The builder doesn't set progress_hooks by default
    # but the downloader should add them before creating YoutubeDL
    opts = _build_ytdlp_opts()
    assert "progress_hooks" not in opts  # Builder leaves it unset
