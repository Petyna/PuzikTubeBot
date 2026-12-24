<div align="center">
  <img width="200" height="200" alt="PuzikTubeBot Logo" src="https://github.com/user-attachments/assets/c47b75ec-b23d-401d-bbda-71d98a3213d7" />

  # PuzikTubeBot

  **Drop a link or search a track — get the file.**  
  A Telegram bot (`@PuzikTubeBot`) for downloading media from YouTube, SoundCloud, Spotify, TikTok, Twitter/X, and Instagram — in DMs, group chats, and inline mode.

  <p>
    <a href="#english">English</a> •
    <a href="#українська">Українська</a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white" alt="Python 3.11+">
    <img src="https://img.shields.io/badge/FFmpeg-Required-green?logo=ffmpeg&logoColor=white" alt="FFmpeg">
    <img src="https://img.shields.io/badge/Node.js-22+-339933?logo=node.js&logoColor=white" alt="Node.js 22+">
    <img src="https://img.shields.io/badge/Telegram-Bot-26A5E4?logo=telegram&logoColor=white" alt="Telegram Bot">
  </p>
</div>

---

<a name="english"></a>
## 🇬🇧 English

### Features
- **Direct link downloads** in private DMs with format & quality selection
- **Inline mode (`@PuzikTubeBot <song>` or `<link>`)** powered by Deezer search + cached `file_id` instant replay, cover art, and automatic metadata captions
- **Group chat triggers** — `/download`, `/dl`, or `@PuzikTubeBot` mention (direct or replying to a message with a link), compatible with **Group Privacy Mode ON**
- **Smart caching** — stores Telegram `file_id`s with track metadata (plus an optional private cache channel for silent inline uploads)
- **Live progress updates**, concurrent download limits, and automatic temp-file cleanup

### Supported Platforms
| Platform | Supported Media |
| :--- | :--- |
| **YouTube** | Videos & audio (with quality selection), playlists |
| **SoundCloud** | Tracks & playlists |
| **Spotify** | Tracks, albums & playlists *(metadata resolved automatically + YouTube matching, no API key required)* |
| **TikTok & Twitter/X** | Videos & audio |
| **Instagram** | Photos, videos & carousels *(via `gallery-dl`)* |

---

### Quick Start

**Prerequisites**
- **Python 3.11+**
- **FFmpeg** installed and on your `PATH`
- **Node.js 22+** installed and on your `PATH` *(used by `yt-dlp` for YouTube JS challenge solving)*
- A **Telegram Bot Token** from [@BotFather](https://t.me/BotFather)

**1. Clone & install dependencies**
```bash
git clone [https://github.com/Petyna/PuzikTubeBot.git](https://github.com/Petyna/PuzikTubeBot.git)
cd PuzikTubeBot

python -m venv venv

# Activate virtual environment:
# Windows (PowerShell):
venv\Scripts\activate
# Windows (Git Bash):
source venv/Scripts/activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
```

**2. Configure environment**
Copy `.env.example` to `.env`:
```env
BOT_TOKEN=your_telegram_bot_token_here

# Optional: private channel ID (-100...) where the bot silently uploads inline audio
CACHE_CHAT_ID=-1001234567890

# Optional: auto-update yt-dlp on startup (disabled by default)
AUTO_UPDATE_YTDLP=false
```

**3. Configure `@BotFather` (recommended for inline & groups)**
- `/setinline` → enable inline mode with a placeholder (e.g. `Search a song or paste a link...`)
- `/setinlinefeedback` → set to `100%`
- `/setcommands`:
  ```text
  download - Download audio or video from a link
  dl - Short alias for /download
  ```

**4. Run the bot**
```bash
python main.py
```
Press `Ctrl+C` to stop.

*(Optional)* For private or age-restricted content, place `cookies.txt` or `instagram_cookies.txt` in the project root folder.

---

### Usage
- **Private DM:** Send any supported link, pick your format/quality, and wait for the file.
- **Inline mode:** Type `@PuzikTubeBot future draco` to search tracks, or `@PuzikTubeBot soundcloud.com/...` to download a link directly. Cached songs send instantly; uncached tracks upload with cover art and replace the placeholder in place *(tap the button if Telegram skips auto-triggering, e.g. in private channels)*.
- **Group chats:** Reply to any message containing a link with `/download`, `/dl`, or `@PuzikTubeBot` — or send `/download <link>` directly.

<details>
<summary><strong>🔧 Troubleshooting</strong></summary>
<br>

- **Missing `BOT_TOKEN`:** Ensure `.env` exists in the project root and contains a valid token.
- **YouTube `HTTP Error 403: Forbidden`:**
  1. Confirm **Node.js 22+** is installed (`node --version`) and `"yt-dlp[default]"` is up to date (`python -m pip install -U "yt-dlp[default]"`).
  2. If you use `cookies.txt`, try removing or refreshing it — stale cookies frequently trigger 403s.
- **FFmpeg errors:** Confirm `ffmpeg -version` works in your terminal.
- **Inline uploads sent in DM instead of silently:** Make sure the bot is an admin in your private cache channel and `CACHE_CHAT_ID` uses the `-100...` Bot API format.
- **Inline downloads stuck on placeholder:** Confirm `/setinlinefeedback` is set to `100%` in `@BotFather`, or tap the inline button to trigger it manually.

</details>

---

<a name="українська"></a>
## 🇺🇦 Українська

### Можливості
- **Завантаження за посиланням** у приватних повідомленнях із вибором формату та якості
- **Inline-режим (`@PuzikTubeBot <трек>` або `<посилання>`)** — пошук через Deezer, миттєве надсилання з кешу `file_id`, обкладинки та підписи з назвою треку
- **Робота в групових чатах** — `/download`, `/dl` або згадка `@PuzikTubeBot` (напряму або відповіддю на повідомлення з посиланням), працює з увімкненим **Group Privacy Mode**
- **Розумний кеш** — зберігає Telegram `file_id` разом із метаданими треку (та підтримує опційний приватний канал-кеш для тихого завантаження в inline-режимі)
- **Прогрес наживо**, ліміти на паралельні завантаження та автоочищення тимчасових файлів

### Підтримувані платформи
| Платформа | Доступний контент |
| :--- | :--- |
| **YouTube** | Відео та аудіо (з вибором якості), плейлисти |
| **SoundCloud** | Треки та плейлисти |
| **Spotify** | Треки, альбоми та плейлисти *(автоматичне визначення метаданих + пошук на YouTube, без API-ключа)* |
| **TikTok та Twitter/X** | Відео та аудіо |
| **Instagram** | Фото, відео та каруселі *(через `gallery-dl`)* |

---

### Швидкий старт

**Необхідні компоненти**
- **Python 3.11+**
- **FFmpeg** (встановлений і доданий до системної змінної `PATH`)
- **Node.js 22+** (встановлений і доданий до `PATH` — *потрібен `yt-dlp` для проходження JS-перевірок YouTube*)
- **Токен Telegram-бота** від [@BotFather](https://t.me/BotFather)

**1. Клонування та інсталяція**
```bash
git clone [https://github.com/Petyna/PuzikTubeBot.git](https://github.com/Petyna/PuzikTubeBot.git)
cd PuzikTubeBot

python -m venv venv

# Активація віртуального оточення:
# Windows (PowerShell):
venv\Scripts\activate
# Windows (Git Bash):
source venv/Scripts/activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
```

**2. Налаштування оточення**
Скопіюйте `.env.example` у `.env`:
```env
BOT_TOKEN=ваш_токен_бота_тут

# Опційно: ID приватного каналу (-100...) для тихого завантаження inline-аудіо
CACHE_CHAT_ID=-1001234567890

# Опційно: автооновлення yt-dlp під час запуску (вимкнено за замовчуванням)
AUTO_UPDATE_YTDLP=false
```

**3. Налаштування `@BotFather` (для inline-режиму та груп)**
- `/setinline` → увімкніть inline-режим із підказкою (наприклад, `Пошук треку або посилання...`)
- `/setinlinefeedback` → встановіть `100%`
- `/setcommands`:
  ```text
  download - Завантажити аудіо або відео за посиланням
  dl - Коротка команда для /download
  ```

**4. Запуск**
```bash
python main.py
```
Для зупинки натисніть `Ctrl+C`.

*(Опційно)* Для приватного або вікового контенту додайте `cookies.txt` або `instagram_cookies.txt` до кореневої папки проєкту.

---

### Використання
- **Приватні повідомлення:** Надішліть посилання з підтримуваної платформи, оберіть формат і якість та дочекайтеся файлу.
- **Inline-режим:** Введіть `@PuzikTubeBot future draco` для пошуку треку або `@PuzikTubeBot soundcloud.com/...` для прямого завантаження посилання. Треки з кешу надсилаються миттєво; нові завантажуються з обкладинкою та замінюють повідомлення на місці *(натисніть кнопку, якщо Telegram не запустив завантаження автоматично, наприклад у приватному каналі)*.
- **Групові чати:** Відповідайте на повідомлення з посиланням командою `/download`, `/dl` або згадкою `@PuzikTubeBot` — або надішліть `/download <посилання>` напряму.

<details>
<summary><strong>🔧 Вирішення проблем</strong></summary>
<br>

- **Немає `BOT_TOKEN`:** Перевірте, чи створено `.env` у кореневій папці та чи правильно вказано токен.
- **Помилка YouTube `HTTP Error 403: Forbidden`:**
  1. Переконайтеся, що встановлено **Node.js 22+** (`node --version`) і оновлено `yt-dlp[default]` (`python -m pip install -U "yt-dlp[default]"`).
  2. Якщо ви використовуєте `cookies.txt`, спробуйте прибрати або оновити їх — застарілі кукі часто спричиняють помилку 403.
- **Помилки FFmpeg:** Переконайтеся, що команда `ffmpeg -version` працює у терміналі.
- **Inline-треки надсилаються у приватні повідомлення:** Переконайтеся, що бот є адміністратором приватного каналу-кешу, а `CACHE_CHAT_ID` має формат `-100...`.
- **Inline-завантаження зависає на плейсхолдері:** Перевірте, чи `/setinlinefeedback` у `@BotFather` встановлено на `100%`, або натисніть кнопку під повідомленням.

</details>
