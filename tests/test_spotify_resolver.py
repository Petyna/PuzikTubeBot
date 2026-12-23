"""Tests for Spotify resolver module."""

import json
import pytest

from spotify_resolver import (
    calculate_title_similarity,
    score_youtube_candidate,
    extract_track_metadata,
    extract_playlist_metadata,
)


def test_calculate_title_similarity_exact_match():
    """Test exact title match returns 1.0."""
    assert calculate_title_similarity("Test Song", "Test Song") == 1.0


def test_calculate_title_similarity_contains():
    """Test when one title contains the other."""
    assert calculate_title_similarity("Test Song Official", "Test Song") == 0.8
    assert calculate_title_similarity("Test Song", "Test Song Official") == 0.8


def test_calculate_title_similarity_partial():
    """Test partial word overlap."""
    sim = calculate_title_similarity("Test Song Audio", "Test Song")
    assert 0 < sim < 1.0


def test_calculate_title_similarity_no_match():
    """Test no similarity."""
    sim = calculate_title_similarity("Completely Different", "No Match Here")
    assert sim == 0.0


def test_score_youtube_candidate_perfect_match():
    """Test perfect match gets high score."""
    score = score_youtube_candidate(
        youtube_title="Summrs - Downfall",
        youtube_channel="Summrs",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    assert score >= 90  # Should be very high


def test_score_youtube_candidate_artist_mismatch_heavy_penalty():
    """Test artist mismatch gets heavy penalty (reject candidate)."""
    score = score_youtube_candidate(
        youtube_title="TRUSTcompany - Downfall",
        youtube_channel="TRUSTcompany",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    assert score < 50  # Should be heavily penalized due to missing artist


def test_score_youtube_candidate_artist_in_title():
    """Test artist in title still scores well."""
    score = score_youtube_candidate(
        youtube_title="Summrs - Downfall Official Audio",
        youtube_channel="Some Channel",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    assert score >= 60  # Artist in title should still score well


def test_score_youtube_candidate_duration_mismatch():
    """Test duration mismatch penalizes score."""
    score = score_youtube_candidate(
        youtube_title="Summrs - Downfall",
        youtube_channel="Summrs",
        youtube_duration=3600,  # 1 hour
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    assert score < 70  # Should be penalized for huge duration diff


def test_score_youtube_candidate_remix_penalty():
    """Test remix keyword in title is penalized."""
    score = score_youtube_candidate(
        youtube_title="Summrs - Downfall (Slowed + Reverb)",
        youtube_channel="Summrs",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    # Should be penalized for slowed/reverb keywords
    assert score < score_youtube_candidate(
        youtube_title="Summrs - Downfall",
        youtube_channel="Summrs",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )


def test_score_youtube_candidate_live_penalty():
    """Test live keyword in title is penalized."""
    score = score_youtube_candidate(
        youtube_title="Summrs - Downfall (Live at Concert)",
        youtube_channel="Summrs",
        youtube_duration=240,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    # Should be penalized for live keyword
    original_score = score_youtube_candidate(
        youtube_title="Summrs - Downfall",
        youtube_channel="Summrs",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    assert score < original_score


def test_score_youtube_candidate_no_clipping():
    """Test score is never negative."""
    score = score_youtube_candidate(
        youtube_title="Bad Match - 1 Hour Loop",
        youtube_channel="Random",
        youtube_duration=3600,
        target_title="Good Song",
        target_artists=["Good Artist"],
        target_duration_ms=180000,
    )
    assert score >= 0


def test_score_youtube_candidate_collab_both_artists():
    """Collab track matches all target artists across title/channel and scores highest."""
    score = score_youtube_candidate(
        youtube_title="Future & Young Thug - No Cap",
        youtube_channel="Future",
        youtube_duration=185,
        target_title="No Cap",
        target_artists=["Young Thug", "Future"],
        target_duration_ms=185000,
    )
    # Title match + full artist match + duration match
    assert score >= 90


def test_score_youtube_candidate_collab_beats_single_artist():
    """Matching both collab artists beats a single-artist candidate for the same title."""
    collab_score = score_youtube_candidate(
        youtube_title="Future & Young Thug - No Cap",
        youtube_channel="Future",
        youtube_duration=185,
        target_title="No Cap",
        target_artists=["Young Thug", "Future"],
        target_duration_ms=185000,
    )
    single_artist_score = score_youtube_candidate(
        youtube_title="Future - No Cap",
        youtube_channel="Future",
        youtube_duration=185,
        target_title="No Cap",
        target_artists=["Young Thug", "Future"],
        target_duration_ms=185000,
    )
    assert collab_score > single_artist_score


def test_score_youtube_candidate_empty_channel_no_false_match():
    """Empty channel ('' is a substring of everything) must not grant false artist matches."""
    score = score_youtube_candidate(
        youtube_title="Downfall",
        youtube_channel="",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    # Only title similarity + duration; no artist points because channel is empty
    # and "Summrs" is absent from the title.
    assert score < 50


def test_score_youtube_candidate_empty_channel_beats_title_only():
    """Empty-channel candidate is penalized but still beats a wrong-artist candidate."""
    empty_channel_score = score_youtube_candidate(
        youtube_title="Downfall",
        youtube_channel="",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    wrong_artist_score = score_youtube_candidate(
        youtube_title="TRUSTcompany - Downfall",
        youtube_channel="TRUSTcompany",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    # Both get the -50 penalty, but the empty-channel one has a cleaner title
    assert empty_channel_score >= wrong_artist_score


def test_score_youtube_candidate_wrong_artist_loses_to_right_artist():
    """TRUSTcompany candidate loses to Summrs candidate for target artist Summrs."""
    right_artist_score = score_youtube_candidate(
        youtube_title="Summrs - Downfall",
        youtube_channel="Summrs",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    wrong_artist_score = score_youtube_candidate(
        youtube_title="TRUSTcompany - Downfall",
        youtube_channel="TRUSTcompany",
        youtube_duration=180,
        target_title="Downfall",
        target_artists=["Summrs"],
        target_duration_ms=180000,
    )
    assert right_artist_score > wrong_artist_score


def test_extract_track_metadata():
    """Test extracting track metadata from __NEXT_DATA__."""
    next_data = {
        "props": {
            "pageProps": {
                "state": {
                    "data": {
                        "entity": {
                            "name": "Downfall",
                            "duration": {
                                "totalMilliseconds": 180000
                            },
                            "artists": {
                                "items": [
                                    {
                                        "profile": {
                                            "name": "Summrs"
                                        }
                                    }
                                ]
                            },
                            "coverArt": {
                                "sources": [
                                    {
                                        "url": "https://example.com/cover.jpg",
                                        "width": 640,
                                        "height": 640
                                    }
                                ]
                            }
                        }
                    }
                }
            }
        }
    }
    
    metadata = extract_track_metadata(next_data)
    assert metadata is not None
    assert metadata["title"] == "Downfall"
    assert metadata["artists"] == ["Summrs"]
    assert metadata["duration_ms"] == 180000
    assert metadata["cover"] == "https://example.com/cover.jpg"


def test_extract_track_metadata_missing_fields():
    """Test extracting track metadata with missing fields."""
    next_data = {
        "props": {
            "pageProps": {
                "state": {
                    "data": {
                        "entity": {
                            "name": "Downfall",
                        }
                    }
                }
            }
        }
    }
    
    metadata = extract_track_metadata(next_data)
    assert metadata is not None
    assert metadata["title"] == "Downfall"
    assert metadata["artists"] == []
    assert metadata["duration_ms"] is None
    assert metadata["cover"] is None


def test_extract_track_metadata_no_entity():
    """Test extracting track metadata when entity is missing."""
    next_data = {
        "props": {
            "pageProps": {
                "state": {
                    "data": {}
                }
            }
        }
    }
    
    metadata = extract_track_metadata(next_data)
    assert metadata is None


def test_extract_playlist_metadata():
    """Test extracting playlist metadata from __NEXT_DATA__."""
    next_data = {
        "props": {
            "pageProps": {
                "state": {
                    "data": {
                        "entity": {
                            "name": "My Playlist",
                            "tracks": {
                                "items": [
                                    {
                                        "item": {
                                            "name": "Track 1",
                                            "duration": {
                                                "totalMilliseconds": 180000
                                            },
                                            "artists": {
                                                "items": [
                                                    {
                                                        "profile": {
                                                            "name": "Artist 1"
                                                        }
                                                    }
                                                ]
                                            }
                                        }
                                    },
                                    {
                                        "item": {
                                            "name": "Track 2",
                                            "duration": {
                                                "totalMilliseconds": 200000
                                            },
                                            "artists": {
                                                "items": [
                                                    {
                                                        "profile": {
                                                            "name": "Artist 2"
                                                        }
                                                    }
                                                ]
                                            }
                                        }
                                    }
                                ]
                            }
                        }
                    }
                }
            }
        }
    }
    
    metadata = extract_playlist_metadata(next_data)
    assert metadata is not None
    assert metadata["name"] == "My Playlist"
    assert len(metadata["tracks"]) == 2
    assert metadata["tracks"][0]["title"] == "Track 1"
    assert metadata["tracks"][0]["artists"] == ["Artist 1"]
    assert metadata["tracks"][0]["duration_ms"] == 180000


def test_extract_playlist_metadata_no_entity():
    """Test extracting playlist metadata when entity is missing."""
    next_data = {
        "props": {
            "pageProps": {
                "state": {
                    "data": {}
                }
            }
        }
    }
    
    metadata = extract_playlist_metadata(next_data)
    assert metadata is None
