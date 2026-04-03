# Transcription Platform

Веб-платформа для транскрипции аудио и видео файлов с поддержкой русского языка,
таймкодами и автоматическим кратким содержанием.

---

## Что умеет платформа

- Принимает аудио: MP3, M4A, WAV, OGG, OPUS, FLAC, WebM
- Принимает видео: MP4, MOV, AVI, MKV, WebM
- Транскрибирует через OpenAI Whisper API
- Разбивает длинные файлы на чанки (по 10 мин) для обхода лимита Whisper 25 МБ
- Автоматически извлекает аудио из видео через FFmpeg
- Возвращает полный текст с таймкодами
- Генерирует краткое содержание через GPT-4o-mini
- Позволяет скачать результат в .txt

---

## Архитектура

```
transcription-platform/
├── backend/
│   ├── main.py            # FastAPI: HTTP-роуты, загрузка файлов
│   ├── transcription.py   # Логика транскрипции: Whisper API + chunking
│   ├── summary.py         # Генерация резюме через GPT-4o-mini
│   ├── config.py          # Настройки через pydantic-settings (.env)
│   ├── utils.py           # Утилиты: валидация, ffmpeg, разбивка файлов
│   └── requirements.txt   # Python зависимости
├── frontend/
│   └── index.html         # SPA — весь интерфейс в одном файле
├── .env.example           # Пример переменных окружения
└── DESCRIPTION.md         # Этот файл
```

---

## Поток обработки файла

```
Пользователь загружает файл
         │
         ▼
main.py  → валидация формата и размера (utils.py)
         │
         ▼
utils.py → если видео: FFmpeg извлекает аудио → .mp3
         │
         ▼
utils.py → если файл > 25 МБ: разбивка на 10-минутные чанки
         │
         ▼
transcription.py → Whisper API для каждого чанка
                   (verbose_json: текст + таймкоды сегментов)
         │
         ▼
transcription.py → склейка чанков, коррекция таймкодов
         │
         ▼
summary.py → GPT-4o-mini генерирует краткое содержание (3-5 предложений)
         │
         ▼
main.py  → JSON-ответ с текстом, таймкодами, резюме
         │
         ▼
frontend → отображение результата + скачивание .txt
```

---

## Технологии

| Компонент        | Технология                  |
|------------------|-----------------------------|
| Backend          | Python 3.11 + FastAPI       |
| Транскрипция     | OpenAI Whisper API          |
| Резюме           | OpenAI GPT-4o-mini          |
| Обработка видео  | FFmpeg (системная утилита)  |
| Конфигурация     | pydantic-settings + .env    |
| Frontend         | HTML + Tailwind CSS + Vanilla JS |
| Хранение файлов  | Временная папка /tmp (авточистка) |

---

## Роуты API

| Метод | Путь              | Описание                              |
|-------|-------------------|---------------------------------------|
| GET   | /                 | Веб-интерфейс (index.html)            |
| GET   | /health           | Проверка состояния сервиса            |
| POST  | /api/transcribe   | Загрузить файл и получить транскрипцию |

### POST /api/transcribe

**Form-data параметры:**
- `file` (required) — аудио или видео файл
- `language` (default: `ru`) — язык для Whisper (ru, en, и др.)
- `with_summary` (default: `true`) — генерировать краткое содержание
- `with_timestamps` (default: `true`) — включить таймкоды в ответ

**Пример ответа:**
```json
{
  "success": true,
  "filename": "meeting.mp4",
  "language": "ru",
  "duration_seconds": 3720.5,
  "text": "Добрый день, сегодня мы обсудим...",
  "summary": "Встреча посвящена обсуждению квартального плана...",
  "segments": [
    { "start": 0.0, "end": 4.2, "text": "Добрый день, сегодня мы обсудим" },
    { "start": 4.2, "end": 8.7, "text": "квартальные результаты и планы на следующий период" }
  ]
}
```

---

## Установка и запуск

### 1. Системные зависимости

```bash
# macOS
brew install ffmpeg

# Ubuntu/Debian
sudo apt install ffmpeg
```

### 2. Python окружение

```bash
cd transcription-platform/backend
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Переменные окружения

```bash
cp .env.example .env
# Открой .env и вставь OPENAI_API_KEY
```

### 4. Запуск

```bash
cd backend
python main.py
# Сервер запустится на http://localhost:8000
```

Открой браузер: **http://localhost:8000**

---

## Стоимость API (ориентир)

| Операция          | Модель         | Цена          |
|-------------------|----------------|---------------|
| Транскрипция      | whisper-1      | $0.006 / мин  |
| Краткое содержание | gpt-4o-mini   | ~$0.002 / запрос |

Час аудио ≈ $0.36 (только транскрипция).

---

## Ограничения

- Максимальный размер файла: 500 МБ (настраивается в .env)
- Чанки: по 10 минут (Whisper лимит — 25 МБ на файл)
- Требуется FFmpeg для обработки видео
- Временные файлы удаляются после обработки автоматически
