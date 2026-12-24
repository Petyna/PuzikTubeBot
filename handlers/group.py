import re
from typing import Optional

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from handlers.download import handle_incoming_url

_bot_username: Optional[str] = None

_URL_RE = re.compile(r"https?://\S+")


def _strip_trailing_punct(url: str) -> str:
    while url and url[-1] in ")] ,.":
        url = url[:-1]
    return url


def _extract_url(message: Message) -> Optional[str]:
    for source in (message.text, message.caption):
        entities = message.entities if source == message.text else message.caption_entities
        if entities:
            for entity in entities:
                if entity.type == "text_link" and entity.url:
                    url = _strip_trailing_punct(entity.url)
                    if url:
                        return url

    for source in (message.text, message.caption):
        if source:
            match = _URL_RE.search(source)
            if match:
                url = _strip_trailing_punct(match.group(0))
                if url:
                    return url

    return None


async def _get_bot_username(bot: Bot) -> str:
    global _bot_username
    if _bot_username is None:
        me = await bot.me()
        _bot_username = (me.username or "").lower()
    return _bot_username


async def handle_group_trigger(message: Message, bot: Bot, state: FSMContext) -> None:
    if message.via_bot is not None:
        return
    if message.from_user and message.from_user.is_bot:
        return

    url = _extract_url(message)

    if not url and message.reply_to_message:
        url = _extract_url(message.reply_to_message)

    if not url:
        await message.answer(
            "Reply to a message with a link using /download, /dl, "
            "or @PuzikTubeBot, or send /download <link>."
        )
        return

    forwarded = message.model_copy(update={"text": url, "text_entities": []})
    await handle_incoming_url(forwarded, state)


async def _mention_filter(message: Message) -> bool:
    if message.chat.type not in ("group", "supergroup"):
        return False

    if message.via_bot is not None:
        return False
    if message.from_user and message.from_user.is_bot:
        return False

    username = await _get_bot_username(message.bot)
    if not username:
        return False

    text = (message.text or message.caption or "").lower()
    return f"@{username}" in text


def register_group_handlers(dp: Dispatcher) -> None:
    dp.message.register(handle_group_trigger, Command("download", "dl"))
    dp.message.register(handle_group_trigger, _mention_filter)