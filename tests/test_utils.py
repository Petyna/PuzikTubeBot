"""Tests for utility functions."""

import pytest

from utils import normalize_url


def test_normalize_url_strips_tracking_params():
    """Test that normalize_url strips common tracking parameters."""
    url = "https://youtube.com/watch?v=abc123&utm_source=twitter&utm_medium=social"
    normalized = normalize_url(url)
    assert "utm_source" not in normalized
    assert "utm_medium" not in normalized
    assert "v=abc123" in normalized


def test_normalize_url_strips_fbclid():
    """Test that normalize_url strips fbclid parameter."""
    url = "https://example.com/page?fbclid=test123"
    normalized = normalize_url(url)
    assert "fbclid" not in normalized


def test_normalize_url_strips_gclid():
    """Test that normalize_url strips gclid parameter."""
    url = "https://example.com/page?gclid=test456"
    normalized = normalize_url(url)
    assert "gclid" not in normalized


def test_normalize_url_strips_si():
    """Test that normalize_url strips si parameter."""
    url = "https://youtube.com/watch?v=abc123&si=test789"
    normalized = normalize_url(url)
    assert "si" not in normalized


def test_normalize_url_preserves_list_param():
    """Test that normalize_url preserves YouTube playlist 'list' parameter."""
    url = "https://youtube.com/watch?v=abc123&list=PLtest123"
    normalized = normalize_url(url)
    assert "list=PLtest123" in normalized
    assert "v=abc123" in normalized


def test_normalize_url_preserves_essential_params():
    """Test that normalize_url preserves non-tracking parameters."""
    url = "https://youtube.com/watch?v=abc123&t=10s"
    normalized = normalize_url(url)
    assert "v=abc123" in normalized


def test_normalize_url_with_no_query():
    """Test that normalize_url handles URLs without query strings."""
    url = "https://youtube.com/watch?v=abc123"
    normalized = normalize_url(url)
    assert normalized == url


def test_normalize_url_strips_fragment():
    """Test that normalize_url strips URL fragments."""
    url = "https://example.com/page#section"
    normalized = normalize_url(url)
    assert "#" not in normalized


def test_normalize_url_malformed():
    """Test that normalize_url handles malformed URLs gracefully."""
    url = "not-a-url"
    normalized = normalize_url(url)
    assert normalized == url


def test_normalize_url_multiple_tracking_params():
    """Test that normalize_url strips multiple tracking parameters."""
    url = "https://example.com?utm_source=google&utm_medium=cpc&fbclid=xyz&si=abc&ref=share"
    normalized = normalize_url(url)
    assert "utm_source" not in normalized
    assert "utm_medium" not in normalized
    assert "fbclid" not in normalized
    assert "si" not in normalized
    assert "ref" not in normalized
