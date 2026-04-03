"""
config.py — Настройки платформы через pydantic-settings.

Все значения читаются из файла .env в корне проекта.
Если переменная не задана в .env — используется значение по умолчанию.
"""

from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    # ── Deepgram ─────────────────────────────────────────────────────────────
    # API-ключ из console.deepgram.com
    deepgram_api_key: str = ""

    # Модель Deepgram. nova-2 — лучшее соотношение скорости и качества.
    # Для русского языка доступна nova-2.
    deepgram_model: str = "nova-2"

    # ── OpenAI (только для резюме, необязательно) ────────────────────────────
    # Если не задан — краткое содержание будет недоступно.
    openai_api_key: str = ""
    summary_model: str = "gpt-4o-mini"

    # ── Файлы ────────────────────────────────────────────────────────────────
    max_file_size_mb: int = 500
    temp_dir: str = "/tmp/transcription_platform"

    # ── Языки ────────────────────────────────────────────────────────────────
    default_language: str = "ru"

    # ── Допустимые форматы ───────────────────────────────────────────────────
    audio_formats: List[str] = [
        "mp3", "m4a", "wav", "ogg", "opus",
        "flac", "webm", "mpga", "mpeg",
    ]
    video_formats: List[str] = [
        "mp4", "mov", "avi", "mkv", "webm",
    ]

    @property
    def allowed_formats(self) -> List[str]:
        """Все допустимые форматы файлов."""
        return self.audio_formats + self.video_formats

    @property
    def max_file_size_bytes(self) -> int:
        """Максимальный размер в байтах."""
        return self.max_file_size_mb * 1024 * 1024

    model_config = {
        # Ищет .env в папке backend/ или на уровень выше
        "env_file": (".env", "../.env"),
        "env_file_encoding": "utf-8",
    }


# Глобальный объект настроек — импортируется во всех других модулях
settings = Settings()
