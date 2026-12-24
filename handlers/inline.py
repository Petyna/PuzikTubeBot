import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlparse

import aiohttp
from aiogram import Dispatcher, F
from aiogram.types import (
    CallbackQuery,
    ChosenInlineResult,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InlineQueryResultCachedAudio,
    InputMediaAudio,
    InputTextMessageContent,
)

from cache_manager import get_cache_manager
from config import CACHE_CHAT_ID, CACHE_ENABLED, DOWNLOAD_DIR, MAX_FILE_SIZE, logger
from spotify_resolver import find_best_youtube_match
from utils import normalize_url
from ytdlp_helper import build_ytdlp_opts, run_ytdlp_in_process

DEEZER_SEARCH_URL = "https://api.deezer.com/search"
DEEZER_TRACK_URL = "https://api.deezer.com/track"

URL_PATTERN = re.compile(
    r"""
    (?:
        https?://[^\s<]+
        | (?:www\.)?(?:
            soundcloud\.com
            | open\.spotify\.com
            | music\.youtube\.com
            | youtu\.be
            | youtube\.com
            | tiktok\.com
            | x\.com
            | twitter\.com
        )/[^\s<]+
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)


def _extract_supported_url(query: str) -> Optional[str]:
    match = URL_PATTERN.search(query)
    if not match:
        return None

    url = match.group(0)
    if not url.startswith("http://") and not url.startswith("https://"):
        url = f"https://{url}"

    return normalize_url(url)


def _url_platform(url: str) -> str:
    host = urlparse(url).hostname or ""
    host = host.removeprefix("www.")
    if host == "youtu.be":
        return "YouTube"
    if host == "soundcloud.com":
        return "SoundCloud"
    if host == "open.spotify.com":
        return "Spotify"
    if host == "music.youtube.com":
        return "YouTube Music"
    if host == "youtube.com":
        return "YouTube"
    if host == "tiktok.com":
        return "TikTok"
    if host in {"x.com", "twitter.com"}:
        return "X/Twitter"
    return "Link"


_in_progress_inline: set[str] = set()


async def _download_cover(url: Optional[str], dest: Path) -> Optional[Path]:
    if not url:
        return None
    try:
        timeout = aiohttp.ClientTimeout(total=4)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                data = await resp.read()
        dest.write_bytes(data)
        return dest
    except Exception as exc:
        logger.debug("Cover download failed (%s): %s", url, exc)
        return None


def _format_duration(seconds: Optional[int]) -> str:
    if not seconds:
        return "?:??"
    mins, secs = divmod(int(seconds), 60)
    return f"{mins}:{secs:02d}"


async def _fetch_deezer_json(url: str) -> Optional[dict]:
    try:
        timeout = aiohttp.ClientTimeout(total=4)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return None
                return await resp.json()
    except Exception as exc:
        logger.warning("Deezer request failed (%s): %s", url, exc)
        return None


async def handle_inline_query(inline_query: InlineQuery) -> None:
    query = (inline_query.query or "").strip()
    results = []

    supported_url = _extract_supported_url(query)
    if supported_url:
        cache_mgr = get_cache_manager() if CACHE_ENABLED else None
        file_id = None
        if cache_mgr:
            file_id = await cache_mgr.get_file_id(supported_url, "audio")

        platform = _url_platform(supported_url)

        if file_id:
            results.append(
                InlineQueryResultCachedAudio(
                    id=f"url_cache_{supported_url}",
                    audio_file_id=file_id,
                    caption=f"🎵 {platform} track\n@PuzikTubeBot",
                )
            )
        else:
            results.append(
                InlineQueryResultArticle(
                    id=f"url_{supported_url}",
                    title=f"{platform} track",
                    description=supported_url,
                    input_message_content=InputTextMessageContent(
                        message_text=f"🎵 {platform} track\n{supported_url}"
                    ),
                    reply_markup=InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                InlineKeyboardButton(
                                    text="⬇️ Download",
                                    callback_data=f"inline_url:{supported_url}",
                                )
                            ]
                        ]
                    ),
                )
            )

        await inline_query.answer(results[:50], cache_time=10, is_personal=False)
        return

    cached_hits = []
    if CACHE_ENABLED:
        cache_mgr = get_cache_manager()
        cached_hits = await cache_mgr.search_file_ids(query, limit=15)
        for key, entry in cached_hits:
            performer = getattr(entry, "performer", None)
            title = getattr(entry, "title", None)
            if performer and title:
                caption = f"🎵 {performer} - {title}\n@PuzikTubeBot"
            elif title:
                caption = f"🎵 {title}\n@PuzikTubeBot"
            else:
                caption = "@PuzikTubeBot"
            results.append(
                InlineQueryResultCachedAudio(
                    id=f"cache_{key}",
                    audio_file_id=entry.file_id,
                    caption=caption,
                )
            )

    if query and len(cached_hits) < 10:
        data = await _fetch_deezer_json(f"{DEEZER_SEARCH_URL}?q={quote(query)}&limit=10")
        tracks = (data or {}).get("data", []) if isinstance(data, dict) else []
        for track in tracks:
            track_id = track.get("id")
            title = track.get("title")
            artist = (track.get("artist") or {}).get("name", "Unknown")
            duration = track.get("duration")
            cover = (track.get("album") or {}).get("cover_medium")
            if not track_id or not title:
                continue

            results.append(
                InlineQueryResultArticle(
                    id=f"dz_{track_id}",
                    title=title,
                    description=f"{artist} • {_format_duration(duration)}",
                    thumbnail_url=cover,
                    input_message_content=InputTextMessageContent(
                        message_text=f"⏳ Downloading: {artist} — {title}..."
                    ),
                    reply_markup=InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                InlineKeyboardButton(
                                    text="⬇️ Download (auto)",
                                    callback_data=f"inline_dl:{track_id}",
                                )
                            ]
                        ]
                    ),
                )
            )

    await inline_query.answer(results[:50], cache_time=10, is_personal=False)


async def handle_inline_download(callback: CallbackQuery) -> None:
    data = callback.data or ""
    if data.startswith("inline_url:"):
        url = data.split(":", 1)[1].strip()
        await callback.answer("Downloading...")

        bot = callback.bot
        target_chat_id = callback.message.chat.id if callback.message else callback.from_user.id
        await _download_url_and_attach_audio(
            bot,
            url,
            inline_message_id=callback.inline_message_id,
            target_chat_id=target_chat_id,
        )
        return

    if not data.startswith("inline_dl:"):
        return

    deezer_id = data.split(":", 1)[1].strip()
    await callback.answer("Downloading...")

    bot = callback.bot
    target_chat_id = callback.message.chat.id if callback.message else callback.from_user.id
    await _download_and_attach_audio(
        bot,
        deezer_id,
        inline_message_id=callback.inline_message_id,
        target_chat_id=target_chat_id,
    )


async def handle_chosen_inline_result(chosen: ChosenInlineResult) -> None:
    result_id = chosen.result_id or ""
    logger.info(
        f"ChosenInlineResult: result_id={chosen.result_id!r}, "
        f"inline_message_id={chosen.inline_message_id!r}"
    )
    if result_id.startswith("url_"):
        url = result_id.split("_", 1)[1]
        if not url:
            logger.warning(
                "ChosenInlineResult: empty URL from result_id=%r, ignoring",
                result_id,
            )
            return
        await _download_url_and_attach_audio(
            chosen.bot,
            url,
            inline_message_id=chosen.inline_message_id,
            target_chat_id=chosen.from_user.id,
        )
        return

    if not result_id.startswith("dz_"):
        logger.warning(
            "ChosenInlineResult: result_id=%r does not start with 'dz_', ignoring",
            result_id,
        )
        return

    deezer_id = result_id.split("_", 1)[1]
    if not deezer_id:
        logger.warning(
            "ChosenInlineResult: empty deezer_id from result_id=%r, ignoring",
            result_id,
        )
        return

    await _download_and_attach_audio(
        chosen.bot,
        deezer_id,
        inline_message_id=chosen.inline_message_id,
        target_chat_id=chosen.from_user.id,
    )


async def _download_url_and_attach_audio(
    bot,
    url: str,
    inline_message_id: Optional[str] = None,
    target_chat_id: Optional[int] = None,
) -> None:
    if inline_message_id and inline_message_id in _in_progress_inline:
        logger.info(
            "URL download already in progress for inline_message_id=%s, skipping",
            inline_message_id,
        )
        return
    if inline_message_id:
        _in_progress_inline.add(inline_message_id)

    temp_dir: Optional[Path] = None
    try:
        if CACHE_ENABLED:
            cache_mgr = get_cache_manager()
            cached_file_id = await cache_mgr.get_file_id(url, "audio")
            if cached_file_id:
                caption = "🎵 Track\n@PuzikTubeBot"
                if inline_message_id:
                    await bot.edit_message_media(
                        inline_message_id=inline_message_id,
                        media=InputMediaAudio(
                            media=cached_file_id,
                            caption=caption,
                        ),
                    )
                elif target_chat_id is not None:
                    await bot.send_audio(
                        chat_id=target_chat_id,
                        audio=cached_file_id,
                        caption=caption,
                    )
                return

        temp_dir = DOWNLOAD_DIR / f"inline_url_{uuid.uuid4().hex[:8]}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        outtmpl = str(temp_dir / "%(title)s.%(ext)s")

        opts = build_ytdlp_opts(
            format_selector="bestaudio[ext=m4a]/bestaudio/best",
            output_template=outtmpl,
            no_playlist=True,
            extract_audio=False,
            concurrent_fragments=8,
            add_metadata=True,
            use_cookies=False,
        )

        success, error, info = await run_ytdlp_in_process(url, opts)
        if not success:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, f"❌ Download failed: {(error or '')[:300]}"
            )
            return

        audio_files = (
            list(temp_dir.glob("*.m4a"))
            + list(temp_dir.glob("*.mp3"))
            + list(temp_dir.glob("*.webm"))
        )
        if not audio_files:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, "❌ No audio file was downloaded."
            )
            return

        audio_path = audio_files[0]
        if audio_path.suffix.lower() not in (".m4a", ".mp3"):
            opts = build_ytdlp_opts(
                format_selector="bestaudio[ext=m4a]/bestaudio/best",
                output_template=outtmpl,
                no_playlist=True,
                extract_audio=True,
                audio_format="m4a",
                audio_quality="0",
                add_metadata=True,
                concurrent_fragments=8,
                use_cookies=False,
            )
            success, error, _ = await run_ytdlp_in_process(url, opts)
            if not success:
                await _notify_inline_failure(
                    bot,
                    inline_message_id,
                    target_chat_id,
                    f"❌ Download failed: {(error or '')[:300]}",
                )
                return
            audio_files = (
                list(temp_dir.glob("*.m4a"))
                + list(temp_dir.glob("*.mp3"))
                + list(temp_dir.glob("*.webm"))
            )
            if not audio_files:
                await _notify_inline_failure(
                    bot, inline_message_id, target_chat_id, "❌ No audio file was downloaded."
                )
                return
            audio_path = audio_files[0]

        info = info or {}
        title = info.get("title") or "Unknown title"
        artist = info.get("uploader") or info.get("artist") or "Unknown artist"
        duration = info.get("duration")
        caption = f"🎵 {artist} - {title}\n@PuzikTubeBot"
        cover_url = info.get("thumbnail")

        cover_path: Optional[Path] = None
        if cover_url:
            cover_path = await _download_cover(cover_url, temp_dir / "cover.jpg")
        if audio_path.suffix.lower() == ".m4a" and cover_path:
            try:
                from mutagen.mp4 import MP4, MP4Cover

                cover_data = cover_path.read_bytes()
                if cover_data:
                    audio = MP4(audio_path)
                    audio["covr"] = [MP4Cover(cover_data, imageformat=MP4Cover.FORMAT_JPEG)]
                    audio.save()
            except Exception as exc:
                logger.debug("Cover embed failed: %s", exc)

        if audio_path.stat().st_size > MAX_FILE_SIZE:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, "❌ File is larger than Telegram's 50 MB limit."
            )
            return

        upload_chat_id = CACHE_CHAT_ID or target_chat_id
        if upload_chat_id is None:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, "❌ No target chat available for upload."
            )
            return

        send_kwargs = {}
        if cover_path:
            send_kwargs["thumbnail"] = FSInputFile(cover_path)
        sent = await bot.send_audio(
            chat_id=upload_chat_id,
            audio=FSInputFile(audio_path, filename=f"{artist} - {title}{audio_path.suffix}"),
            title=title,
            performer=artist,
            duration=duration,
            **send_kwargs,
        )

        file_id = getattr(sent.audio, "file_id", None) if sent and sent.audio else None
        if file_id:
            if CACHE_ENABLED:
                cache_mgr = get_cache_manager()
                await cache_mgr.set_file_id(
                    normalized_url=url,
                    file_id=file_id,
                    media_type="audio",
                    title=title,
                    performer=artist,
                    duration=duration,
                    cover_url=cover_url,
                )

            if inline_message_id:
                await bot.edit_message_media(
                    inline_message_id=inline_message_id,
                    media=InputMediaAudio(
                        media=file_id,
                        title=title,
                        performer=artist,
                        duration=duration,
                        caption=caption,
                    ),
                )
            elif target_chat_id is not None:
                await bot.send_audio(
                    chat_id=target_chat_id,
                    audio=file_id,
                    title=title,
                    performer=artist,
                    duration=duration,
                    caption=caption,
                )
    except Exception as exc:
        logger.error("Inline URL download error: %s", exc, exc_info=True)
        await _notify_inline_failure(
            bot, inline_message_id, target_chat_id, f"❌ Failed: {str(exc)[:300]}"
        )
    finally:
        if inline_message_id:
            _in_progress_inline.discard(inline_message_id)
        if temp_dir and temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


def _resolve_upload_chat_id() -> Optional[int]:
    raw = os.environ.get("CACHE_CHAT_ID", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        logger.warning("Invalid CACHE_CHAT_ID env var: %r", raw)
        return None


async def _download_and_attach_audio(
    bot,
    deezer_id: str,
    inline_message_id: Optional[str] = None,
    target_chat_id: Optional[int] = None,
) -> None:
    if inline_message_id and inline_message_id in _in_progress_inline:
        logger.info(
            "Inline download already in progress for inline_message_id=%s, skipping",
            inline_message_id,
        )
        return
    if inline_message_id:
        _in_progress_inline.add(inline_message_id)

    cache_url = f"deezer:track:{deezer_id}"
    track = await _fetch_deezer_json(f"{DEEZER_TRACK_URL}/{deezer_id}")
    if not track or not track.get("title"):
        await _notify_inline_failure(
            bot, inline_message_id, target_chat_id, "❌ Could not load track info from Deezer."
        )
        return

    title = track["title"]
    artist = (track.get("artist") or {}).get("name", "Unknown")
    duration = track.get("duration")
    album = track.get("album") or {}
    cover_url = album.get("cover_medium")
    embed_cover_url = album.get("cover_big") or cover_url
    caption = f"🎵 {artist} - {title}\n@PuzikTubeBot"

    temp_dir: Optional[Path] = None
    try:
        if CACHE_ENABLED:
            cache_mgr = get_cache_manager()
            cached_file_id = await cache_mgr.get_file_id(cache_url, "audio")
            if cached_file_id:
                if inline_message_id:
                    await bot.edit_message_media(
                        inline_message_id=inline_message_id,
                        media=InputMediaAudio(
                            media=cached_file_id,
                            title=title,
                            performer=artist,
                            duration=duration,
                            caption=caption,
                        ),
                    )
                elif target_chat_id is not None:
                    await bot.send_audio(
                        chat_id=target_chat_id,
                        audio=cached_file_id,
                        title=title,
                        performer=artist,
                        duration=duration,
                        caption=caption,
                    )
                return

        youtube_url = await find_best_youtube_match(
            title, [artist], duration * 1000 if duration else None
        )
        if not youtube_url:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, f"❌ No match found for {artist} — {title}."
            )
            return

        temp_dir = DOWNLOAD_DIR / f"inline_{uuid.uuid4().hex[:8]}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        outtmpl = str(temp_dir / "%(title)s.%(ext)s")

        cover_path = await _download_cover(cover_url, temp_dir / "cover.jpg")

        opts = build_ytdlp_opts(
            format_selector="bestaudio[ext=m4a]/bestaudio/best",
            output_template=outtmpl,
            no_playlist=True,
            extract_audio=False,
            concurrent_fragments=8,
            add_metadata=True,
            use_cookies=False,
        )

        success, error, _ = await run_ytdlp_in_process(youtube_url, opts)
        if not success:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, f"❌ Download failed: {(error or '')[:300]}"
            )
            return

        audio_files = (
            list(temp_dir.glob("*.m4a"))
            + list(temp_dir.glob("*.mp3"))
            + list(temp_dir.glob("*.webm"))
        )
        if not audio_files:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, "❌ No audio file was downloaded."
            )
            return

        audio_path = audio_files[0]
        if audio_path.suffix.lower() not in (".m4a", ".mp3"):
            opts = build_ytdlp_opts(
                format_selector="bestaudio[ext=m4a]/bestaudio/best",
                output_template=outtmpl,
                no_playlist=True,
                extract_audio=True,
                audio_format="m4a",
                audio_quality="0",
                add_metadata=True,
                concurrent_fragments=8,
                use_cookies=False,
            )
            success, error, _ = await run_ytdlp_in_process(youtube_url, opts)
            if not success:
                await _notify_inline_failure(
                    bot,
                    inline_message_id,
                    target_chat_id,
                    f"❌ Download failed: {(error or '')[:300]}",
                )
                return
            audio_files = (
                list(temp_dir.glob("*.m4a"))
                + list(temp_dir.glob("*.mp3"))
                + list(temp_dir.glob("*.webm"))
            )
            if not audio_files:
                await _notify_inline_failure(
                    bot, inline_message_id, target_chat_id, "❌ No audio file was downloaded."
                )
                return
            audio_path = audio_files[0]

        if audio_path.suffix.lower() == ".m4a" and embed_cover_url:
            try:
                from mutagen.mp4 import MP4, MP4Cover

                cover_data = cover_path.read_bytes()
                if cover_data:
                    audio = MP4(audio_path)
                    audio["covr"] = [MP4Cover(cover_data, imageformat=MP4Cover.FORMAT_JPEG)]
                    audio.save()
            except Exception as exc:
                logger.debug("Cover embed failed: %s", exc)

        if audio_path.stat().st_size > MAX_FILE_SIZE:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, "❌ File is larger than Telegram's 50 MB limit."
            )
            return

        cache_chat_id = CACHE_CHAT_ID
        upload_chat_id = cache_chat_id or target_chat_id
        if upload_chat_id is None:
            upload_chat_id = target_chat_id
        if upload_chat_id is None:
            await _notify_inline_failure(
                bot, inline_message_id, target_chat_id, "❌ No target chat available for upload."
            )
            return

        send_kwargs = {}
        if cover_path:
            send_kwargs["thumbnail"] = FSInputFile(cover_path)
        sent = await bot.send_audio(
            chat_id=upload_chat_id,
            audio=FSInputFile(audio_path, filename=f"{artist} - {title}{audio_path.suffix}"),
            title=title,
            performer=artist,
            duration=duration,
            **send_kwargs,
        )

        file_id = getattr(sent.audio, "file_id", None) if sent and sent.audio else None
        if file_id:
            # When uploading to CACHE_CHAT_ID the message stays in the hidden
            # cache channel, so don't delete it. Otherwise, as a fallback,
            # delete the temp upload message from the target chat.
            if cache_chat_id is None:
                try:
                    await bot.delete_message(chat_id=upload_chat_id, message_id=sent.message_id)
                except Exception as del_exc:
                    logger.debug("Could not delete temp upload message: %s", del_exc)

            if CACHE_ENABLED:
                cache_mgr = get_cache_manager()
                await cache_mgr.set_file_id(
                    normalized_url=cache_url,
                    file_id=file_id,
                    media_type="audio",
                    title=title,
                    performer=artist,
                    duration=duration,
                    cover_url=cover_url,
                )

            if inline_message_id:
                await bot.edit_message_media(
                    inline_message_id=inline_message_id,
                    media=InputMediaAudio(
                        media=file_id,
                        title=title,
                        performer=artist,
                        duration=duration,
                        caption=caption,
                    ),
                )
            elif upload_chat_id is not None:
                await bot.send_audio(
                    chat_id=upload_chat_id,
                    audio=file_id,
                    title=title,
                    performer=artist,
                    duration=duration,
                    caption=caption,
                )
    except Exception as exc:
        logger.error("Inline download error: %s", exc, exc_info=True)
        await _notify_inline_failure(
            bot, inline_message_id, target_chat_id, f"❌ Failed: {str(exc)[:300]}"
        )
    finally:
        if inline_message_id:
            _in_progress_inline.discard(inline_message_id)
        if temp_dir and temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


async def _notify_inline_failure(
    bot,
    inline_message_id: Optional[str],
    target_chat_id: Optional[int],
    message: str,
) -> None:
    if inline_message_id:
        try:
            await bot.edit_message_text(
                inline_message_id=inline_message_id,
                text=message,
            )
            return
        except Exception as exc:
            logger.debug("edit_message_text failed: %s", exc)

    if target_chat_id is not None:
        try:
            await bot.send_message(target_chat_id, message)
        except Exception as exc:
            logger.debug("send_message fallback failed: %s", exc)


def register_inline_handlers(dp: Dispatcher) -> None:
    dp.inline_query.register(handle_inline_query)
    dp.chosen_inline_result.register(handle_chosen_inline_result)
    dp.callback_query.register(
        handle_inline_download,
        F.data.startswith("inline_dl:") | F.data.startswith("inline_url:"),
    )