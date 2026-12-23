"""Helper for managing download progress updates."""

import asyncio
import time
from typing import Optional

from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import Message
from config import logger, PROGRESS_UPDATE_INTERVAL


class ProgressTracker:
    """Tracks and updates progress for long-running operations."""

    def __init__(self, message: Message, initial_text: str = "⏳ Starting..."):
        self.message = message
        self.current_text = initial_text
        self._last_update_time = 0
        self._last_percentage: Optional[int] = None
        self._update_task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Initialize progress tracker with initial message."""
        try:
            self.message = await self.message.answer(self.current_text)
            logger.info("Progress tracker started")
        except Exception as exc:
            logger.error("Failed to start progress tracker: %s", exc)

    async def update(self, text: str, force: bool = False, percentage: Optional[int] = None) -> None:
        """
        Update progress message.
        
        Args:
            text: New progress text
            force: If True, update immediately regardless of rate limit
            percentage: Optional percentage (0-100) to skip unchanged values
        """
        async with self._lock:
            # Skip if percentage hasn't changed (unless forced)
            if percentage is not None and self._last_percentage is not None:
                if percentage == self._last_percentage and not force:
                    return
                self._last_percentage = percentage
            
            # Avoid duplicate text updates
            if text == self.current_text and not force:
                return
            
            current_time = time.time()
            time_since_last = current_time - self._last_update_time
            
            # Rate limiting - don't update too frequently
            if not force and time_since_last < PROGRESS_UPDATE_INTERVAL:
                return
            
            try:
                await self.message.edit_text(text)
                self.current_text = text
                self._last_update_time = current_time
            except TelegramRetryAfter as exc:
                # Telegram rate limit - wait and retry
                logger.warning("Telegram rate limit hit, waiting %d seconds", exc.retry_after)
                await asyncio.sleep(exc.retry_after)
                try:
                    await self.message.edit_text(text)
                    self.current_text = text
                    self._last_update_time = time.time()
                except Exception as retry_exc:
                    logger.debug("Progress update retry failed: %s", retry_exc)
            except TelegramBadRequest as exc:
                # Message not modified or other non-critical error
                if "message not modified" in str(exc).lower():
                    logger.debug("Message not modified, skipping update")
                else:
                    logger.debug("Progress update failed (BadRequest): %s", exc)
            except Exception as exc:
                # Silently handle other message edit errors (too old, deleted, etc.)
                logger.debug("Progress update failed: %s", exc)

    async def finish(self, final_text: Optional[str] = None) -> None:
        """Finish progress tracking with optional final message."""
        if final_text:
            await self.update(final_text, force=True)
        logger.info("Progress tracker finished")

    async def error(self, error_text: str) -> None:
        """Update with error message."""
        await self.update(f"❌ {error_text}", force=True)


async def send_with_progress(
    message: Message,
    file_method,
    file_path,
    caption: str,
    **kwargs
) -> bool:
    """
    Send file with progress updates for large files.
    
    Args:
        message: Message to reply to
        file_method: Method to call (e.g., message.answer_video)
        file_path: Path to file
        caption: Caption for the file
        **kwargs: Additional arguments for file_method
    
    Returns:
        True if successful, False otherwise
    """
    from pathlib import Path
    from aiogram.types import FSInputFile
    from config import MAX_FILE_SIZE
    from utils import get_file_size
    
    try:
        file_size = get_file_size(Path(file_path))
        
        # Create FSInputFile
        fs_file = FSInputFile(file_path, filename=Path(file_path).name)
        
        # Send file
        await file_method(
            fs_file,
            caption=caption,
            **kwargs
        )
        
        return True
        
    except Exception as exc:
        logger.error("Error sending file %s: %s", file_path, exc)
        return False
