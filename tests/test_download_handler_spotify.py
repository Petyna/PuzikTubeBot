"""Handler-level tests for Spotify auto-download routing in handle_incoming_url.

Verifies that Spotify links (track/episode and playlist/album/artist/show)
download immediately without the inline options keyboard:
- download_spotify_track / download_spotify_playlist are called directly
- no inline keyboard (message.reply is never called)
- no DownloadStates.waiting_for_choice transition (state.set_state never called)
"""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from handlers.download import handle_incoming_url


def make_spotify_message(url: str) -> AsyncMock:
    """Build a mocked Telegram Message (AsyncMock so async children are awaitable)."""
    message = AsyncMock()
    message.text = url
    message.message_id = 1
    message.from_user = MagicMock(id=42)
    message.chat = MagicMock(id=42)
    return message


class FakeTaskManager:
    """Minimal stand-in for the real task manager used by handle_incoming_url."""

    def __init__(self):
        self.created = []

    async def get_active_tasks_count(self, user_id):
        return 0

    async def create_task(self, owner_id, message_id, url, coro):
        self.created.append((owner_id, message_id, url))
        await coro


def test_spotify_track_downloads_immediately_without_buttons(tmp_path):
    """A Spotify track link downloads straight away: no keyboard, no state change."""
    url = "https://open.spotify.com/track/abc123"
    message = make_spotify_message(url)
    task_mgr = FakeTaskManager()
    state = AsyncMock()

    audio_path = tmp_path / "Track.m4a"
    audio_path.write_bytes(b"audio")

    async def fake_download_track(track_url, msg):
        assert track_url == url
        return audio_path

    async def fake_extract_metadata(path):
        return {"title": "Track", "performer": "Artist", "duration": 100}

    with patch(
        "handlers.download.get_task_manager", return_value=task_mgr
    ), patch(
        "handlers.download.download_spotify_track", side_effect=fake_download_track
    ), patch(
        "downloads.extract_audio_metadata", side_effect=fake_extract_metadata
    ):
        asyncio.run(handle_incoming_url(message, state))

    # Exactly one background task was created for the Spotify URL
    assert len(task_mgr.created) == 1
    assert task_mgr.created[0][2] == url

    # Audio was sent
    message.answer_audio.assert_called_once()
    audio_arg = message.answer_audio.call_args.kwargs["audio"]
    assert audio_arg.path.name.endswith(".m4a")

    # No inline keyboard: the handler must not reply to the original message
    message.reply.assert_not_called()
    # No FSM state transition (no waiting_for_choice / download_audio buttons)
    state.set_state.assert_not_called()
    state.clear.assert_awaited_once()


def test_spotify_playlist_downloads_immediately_without_buttons(tmp_path):
    """A Spotify playlist link downloads straight away via the playlist downloader."""
    url = "https://open.spotify.com/playlist/xyz789"
    message = make_spotify_message(url)
    task_mgr = FakeTaskManager()
    state = AsyncMock()

    audio_path = tmp_path / "01 - Song.m4a"
    audio_path.write_bytes(b"audio")

    async def fake_download_playlist(playlist_url, msg):
        assert playlist_url == url
        return [audio_path]

    async def fake_extract_metadata(path):
        return {"title": "Song"}

    with patch(
        "handlers.download.get_task_manager", return_value=task_mgr
    ), patch(
        "handlers.download.download_spotify_playlist", side_effect=fake_download_playlist
    ), patch(
        "downloads.extract_audio_metadata", side_effect=fake_extract_metadata
    ):
        asyncio.run(handle_incoming_url(message, state))

    assert len(task_mgr.created) == 1
    assert task_mgr.created[0][2] == url

    message.answer_audio.assert_called_once()

    # Summary message reports the sent track
    answer_texts = [
        call.args[0] for call in message.answer.call_args_list if call.args
    ]
    assert any("Spotify playlist download complete" in t for t in answer_texts)
    assert any("Sent: 1 tracks" in t for t in answer_texts)

    # No inline keyboard, no state transition
    message.reply.assert_not_called()
    state.set_state.assert_not_called()


def test_spotify_album_routes_to_playlist_downloader(tmp_path):
    """Collection types other than playlist (e.g. album) also auto-download."""
    url = "https://open.spotify.com/album/album1"
    message = make_spotify_message(url)
    task_mgr = FakeTaskManager()
    state = AsyncMock()

    audio_path = tmp_path / "01 - Album Song.m4a"
    audio_path.write_bytes(b"audio")

    async def fake_download_playlist(playlist_url, msg):
        return [audio_path]

    async def fake_extract_metadata(path):
        return {"title": "Album Song"}

    async def fail_track(track_url, msg):
        raise AssertionError("track downloader should not be used for albums")

    with patch(
        "handlers.download.get_task_manager", return_value=task_mgr
    ), patch(
        "handlers.download.download_spotify_playlist", side_effect=fake_download_playlist
    ), patch(
        "handlers.download.download_spotify_track", side_effect=fail_track
    ), patch(
        "downloads.extract_audio_metadata", side_effect=fake_extract_metadata
    ):
        asyncio.run(handle_incoming_url(message, state))

    message.answer_audio.assert_called_once()
    message.reply.assert_not_called()