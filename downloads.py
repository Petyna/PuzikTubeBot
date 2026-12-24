"""Backward-compatible re-export shim for the ``downloaders`` package.

The implementations moved to ``downloaders/``; every function is re-exported
here so ``from downloads import ...`` keeps working unchanged."""

from downloaders.media import (
    extract_audio_metadata,
    _command_to_opts,
    _is_telegram_compatible_video,
    _build_format_selectors,
    compress_video,
)
from downloaders.youtube import (
    download_video,
    download_youtube_playlist_videos,
    download_audio,
    download_playlist_audio,
)
from downloaders.spotify import (
    _collect_spotify_audio_files,
    download_spotify_track,
    download_spotify_playlist,
)
from downloaders.soundcloud import (
    download_soundcloud_track,
    download_soundcloud_playlist,
)
from downloaders.social import (
    run_gallery_dl,
    download_social_media_media,
    download_tiktok_video,
    download_twitter_video,
    download_tiktok_audio,
    download_twitter_audio,
)

__all__ = [
    'extract_audio_metadata',
    '_command_to_opts',
    '_is_telegram_compatible_video',
    '_build_format_selectors',
    'compress_video',
    'download_video',
    'download_youtube_playlist_videos',
    'download_audio',
    'download_playlist_audio',
    '_collect_spotify_audio_files',
    'download_spotify_track',
    'download_spotify_playlist',
    'download_soundcloud_track',
    'download_soundcloud_playlist',
    'run_gallery_dl',
    'download_social_media_media',
    'download_tiktok_video',
    'download_twitter_video',
    'download_tiktok_audio',
    'download_twitter_audio',
]
