<div align="center">
  <img width="200" height="200" alt="PuzikTubeBot Logo" src="https://github.com/user-attachments/assets/c47b75ec-b23d-401d-bbda-71d98a3213d7" />

  # PuzikTubeBot

  **Drop a link — get the file.**  
  A Telegram bot (`@PuzikTubeBot`) for downloading media from YouTube, SoundCloud, Spotify, TikTok, Twitter/X, and Instagram.

  <p>
    <a href="#english">English</a> •
    <a href="#українська">Українська</a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.11+-blue?logo=python&logoColor=white" alt="Python 3.11+">
    <img src="https://img.shields.io/badge/FFmpeg-Required-green?logo=ffmpeg&logoColor=white" alt="FFmpeg">
    <img src="https://img.shields.io/badge/Telegram-Bot-26A5E4?logo=telegram&logoColor=white" alt="Telegram Bot">
  </p>
</div>

---

<a name="english"></a>
## 🇬🇧 English

### Supported Platforms
| Platform | Supported Media |
| :--- | :--- |
| **YouTube** | Videos & audio (with quality selection), playlists |
| **SoundCloud** | Tracks & playlists |
| **Spotify** | Tracks, albums, playlists, & artists *(via yt-dlp / SpotDL)* |
| **TikTok & Twitter/X** | Videos & audio |
| **Instagram** | Photos, videos, & carousels *(gallery-dl fallback)* |

*Also includes live progress updates, concurrent download limits, and automatic temp-file cleanup.*

---

### Quick Start

**Prerequisites**
* **Python 3.11+** (tested on 3.13)
* **FFmpeg** installed and added to your system `PATH`
* A **Telegram Bot Token** from [@BotFather](https://t.me/BotFather)

**1. Clone & install dependencies**
```bash
git clone https://github.com/Petyna/PuzikTubeBot.git
cd PuzikTubeBot

python -m venv venv

# Activate virtual environment:
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
```

**2. Configure environment**
Copy `.env.example` to `.env` and add your bot token:
```env
BOT_TOKEN=your_telegram_bot_token_here
```

**3. Run the bot**
```bash
python main.py
```
> **Note:** On startup, the bot automatically updates `yt-dlp`, initializes cookie/cache managers, and starts polling. Press `Ctrl+C` to stop.

*(Optional)* For private or age-restricted content, place `cookies.txt` or `instagram_cookies.txt` in the project root folder.

---

### Usage
1. Send any supported link to the bot.
2. Pick your preferred format and quality from the inline buttons.
3. Wait for the download to finish (progress is shown live).

<details>
<summary><strong>🔧 Troubleshooting</strong></summary>
<br>

* **Missing `BOT_TOKEN`:** Ensure `.env` exists in the root directory and contains a valid token.
* **FFmpeg errors:** Confirm `ffmpeg -version` works in your terminal (added to system `PATH`).
* **Spotify errors:** Verify SpotDL is properly configured or test `yt-dlp` manually.
* **Cookie / login errors:** Re-export fresh cookies from your browser.

</details>

---

<a name="українська"></a>
## 🇺🇦 Українська

### Підтримувані платформи
| Платформа | Доступний контент |
| :--- | :--- |
| **YouTube** | Відео та аудіо (з вибором якості), плейлисти |
| **SoundCloud** | Треки та плейлисти |
| **Spotify** | Треки, альбоми, плейлисти та артисти *(через yt-dlp / SpotDL)* |
| **TikTok та Twitter/X** | Відео та аудіо |
| **Instagram** | Фото, відео та каруселі *(fallback через gallery-dl)* |

*Також підтримуються відображення прогресу, ліміти на паралельні завантаження та автоочищення тимчасових файлів.*

---

### Швидкий старт

**Необхідне**
* **Python 3.11+** (перевірено на 3.13)
* **FFmpeg** (встановлений та доданий у системний `PATH`)
* **Токен Telegram-бота** від [@BotFather](https://t.me/BotFather)

**1. Клонування та інсталяція**
```bash
git clone https://github.com/Petyna/PuzikTubeBot.git
cd PuzikTubeBot

python -m venv venv

# Активація віртуального оточення:
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
```

**2. Налаштування оточення**
Скопіюй `.env.example` у `.env` та вкажи свій токен:
```env
BOT_TOKEN=твій_токен_бота_тут
```

**3. Запуск**
```bash
python main.py
```
> **Примітка:** Під час запуску бот автоматично оновлює `yt-dlp`, ініціалізує менеджери кукі та кешу і починає polling. Для зупинки натисни `Ctrl+C`.

*(Опційно)* Для приватного або вікового контенту додай `cookies.txt` або `instagram_cookies.txt` у кореневу папку проєкту.

---

### Використання
1. Надішли боту посилання з підтримуваної платформи.
2. Обери формат та якість за допомогою кнопок.
3. Дочекайся завершення завантаження (прогрес відображається наживо).

<details>
<summary><strong>🔧 Вирішення проблем</strong></summary>
<br>

* **Немає `BOT_TOKEN`:** Перевір, чи створено файл `.env` у кореневій папці та чи правильно вказано токен.
* **Помилки FFmpeg:** Переконайся, що команда `ffmpeg -version` працює у терміналі (додано у `PATH`).
* **Проблеми зі Spotify:** Перевір налаштування SpotDL або роботу `yt-dlp` вручну.
* **Помилки кукі:** Експортуй свіжі кукі з браузера.

</details>
