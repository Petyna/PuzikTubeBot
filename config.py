import logging
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("PuzikTubeBot")

# Bot token loaded from environment/.env
BOT_TOKEN = os.getenv("BOT_TOKEN")

# File size limits (Telegram limits)
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB for regular files
MAX_VIDEO_SIZE = 2000 * 1024 * 1024  # 2GB for videos

# Download directory
DOWNLOAD_DIR = Path("downloads")

# Cookie configuration
COOKIE_FILE = Path(os.getenv("COOKIE_FILE", "cookies.txt"))
COOKIE_MONITOR_INTERVAL = int(os.getenv("COOKIE_MONITOR_INTERVAL", "30"))

# Network / proxy configuration
YTDLP_PROXY = os.getenv("YTDLP_PROXY")

# Cache configuration
CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").lower() in ("true", "1", "yes")
CACHE_TTL = int(os.getenv("CACHE_TTL", "3600"))
CACHE_CLEANUP_INTERVAL = int(os.getenv("CACHE_CLEANUP_INTERVAL", "600"))

# Chat ID used to upload temp files for inline results (optional).
# When set, downloads go to this hidden cache channel and the temp upload
# message is kept; otherwise it is deleted after upload as a fallback.
CACHE_CHAT_ID_RAW = os.getenv("CACHE_CHAT_ID", "").strip()
CACHE_CHAT_ID: Optional[int] = None
if CACHE_CHAT_ID_RAW:
    try:
        CACHE_CHAT_ID = int(CACHE_CHAT_ID_RAW)
    except ValueError:
        logger.warning("Invalid CACHE_CHAT_ID: %r", CACHE_CHAT_ID_RAW)

# Performance settings
MAX_CONCURRENT_DOWNLOADS_PER_USER = int(os.getenv("MAX_CONCURRENT_DOWNLOADS_PER_USER", "3"))
CHUNK_SIZE = 65536  # 64KB chunks for file operations

# Progress update settings
PROGRESS_UPDATE_INTERVAL = int(os.getenv("PROGRESS_UPDATE_INTERVAL", "2"))

# yt-dlp auto-update (optional, defaults to false for faster startup)
AUTO_UPDATE_YTDLP = os.getenv("AUTO_UPDATE_YTDLP", "false").lower() in ("true", "1", "yes")

# yt-dlp concurrent fragment downloads for faster HLS/DASH
YTDLP_CONCURRENT_FRAGMENTS = int(os.getenv("YTDLP_CONCURRENT_FRAGMENTS", "4"))

# Playlist item limit
MAX_PLAYLIST_ITEMS = int(os.getenv("MAX_PLAYLIST_ITEMS", "50"))

# Spotify API configuration
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
SPOTIFY_ENABLED = bool(SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET)


def validate_config() -> None:
    """Validate required configuration and create directories."""
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set. Define it in your environment or .env file.")
    
    DOWNLOAD_DIR.mkdir(exist_ok=True)
