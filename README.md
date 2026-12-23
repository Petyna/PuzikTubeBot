<img width="640" height="640" alt="puziktubebot" src="https://github.com/user-attachments/assets/e191487e-1134-4d96-90f3-0ac564dd3e23" />

PuzikTubeBot

@PuzikTubeBot — Telegram bot that downloads media from YouTube, SoundCloud, Spotify, TikTok, Twitter/X, and Instagram. Drop a link — get the file.
English • Українська

English


Features

• YouTube: Video and audio with quality selection, playlist support
• SoundCloud: Tracks and playlists
• Spotify: Tracks, albums, playlists, and artists (via yt-dlp / SpotDL)
• TikTok & Twitter/X: Video and audio downloads
• Instagram: Photos, videos, and carousels (gallery-dl fallback)
• Built-in Management: Live progress updates, concurrent download limits, and automatic temporary file cleanup

Requirements

• Python 3.11+ (tested on 3.13)
• FFmpeg installed and added to your system PATH
• yt-dlp, gallery-dl, and dependencies from requirements.txt
• A Telegram bot token saved in .env

Setup


1. Clone & Install

bash
git clone https://github.com/Petyna/PuzikTubeBot.git
cd PuzikTubeBot
python -m venv venv

# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
Use code with caution.

2. Environment Configuration

1. Copy .env.example to .env
2. Add your BOT_TOKEN inside .env

3. Optional (Private Content)

• Place cookies.txt or instagram_cookies.txt in the root folder to download age-restricted or private posts.

Running

bash
python main.py
Use code with caution.
On startup, the bot automatically updates yt-dlp, initializes cookie and cache managers, and begins polling. Press Ctrl+C to stop. Temporary files are cleaned automatically.

Usage

1. Send any supported link to the bot.
2. Select your preferred format and quality using the inline keyboard.
3. Wait for the download to complete (playlists may take longer; progress updates are shown).

Troubleshooting

• Missing BOT_TOKEN: Make sure .env exists and contains a valid token.
• FFmpeg errors: Verify FFmpeg is installed and accessible via your system PATH.
• Spotify errors: Ensure SpotDL is configured properly or test yt-dlp manually in your terminal.
• Cookie / login errors: Re-export fresh cookies from your browser.

Ukrainian Version


Можливості

• YouTube: Відео та аудіо з вибором якості, підтримка плейлистів
• SoundCloud: Треки та плейлисти
• Spotify: Треки, альбоми, артисти та плейлисти (через yt-dlp / SpotDL)
• TikTok та Twitter/X: Завантаження відео та аудіо
• Instagram: Фото, відео та каруселі (fallback через gallery-dl)
• Зручність: Відображення прогресу, ліміти на паралельні завантаження та автоочищення тимчасових файлів

Необхідне

• Python 3.11+ (перевірено на 3.13)
• FFmpeg у системному PATH
• yt-dlp, gallery-dl та залежності з requirements.txt
• Токен Telegram-бота у файлі .env

Встановлення


1. Клонування та інсталяція

bash
git clone https://github.com/Petyna/PuzikTubeBot.git
cd PuzikTubeBot
python -m venv venv

# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
Use code with caution.

2. Налаштування оточення

1. Скопіюй .env.example → .env
2. Вкажи свій BOT_TOKEN у файлі .env

3. Опційно (приватний контент)

• Додай cookies.txt або instagram_cookies.txt у кореневу папку для завантаження приватних постів.

Запуск

bash
python main.py
Use code with caution.
Під час запуску бот оновлює yt-dlp, запускає менеджери кукі та кешу й починає polling. Зупинка — Ctrl+C. Тимчасові файли очищаються автоматично.

Використання

1. Надішли боту посилання з підтримуваної платформи.
2. Обери формат та якість через меню кнопок.
3. Дочекайся завершення завантаження (плейлисти можуть вантажитися довше, прогрес відображається).

Проблеми та рішення

• Немає BOT_TOKEN: Перевір, чи створено файл .env і чи правильно вказано токен.
• FFmpeg не працює: Переконайся, що FFmpeg встановлено та додано у системний PATH.
• Проблеми зі Spotify: Перевір налаштування SpotDL або роботу yt-dlp вручну.
• Помилки кукі: Експортуй свіжі кукі з браузера.
