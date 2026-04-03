"""
transcription.py — Транскрипция через Deepgram API (SDK v2, Python 3.9+).
"""

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from deepgram import Deepgram

from config import settings
from utils import (
    cleanup_temp_files,
    extract_audio_from_video,
    get_audio_duration,
    is_video_file,
)

logger = logging.getLogger(__name__)


@dataclass
class TranscriptionResult:
    text: str
    segments: List[dict] = field(default_factory=list)
    duration: float = 0.0
    language: str = "ru"


def transcribe_file(file_path: str, language: str = "ru") -> TranscriptionResult:
    """
    Транскрибирует файл через Deepgram API (SDK v2).
    """
    if not settings.deepgram_api_key:
        raise ValueError("DEEPGRAM_API_KEY не задан. Добавь его в .env файл.")

    extracted_audio_path = None

    try:
        audio_path = file_path

        # ── Видео → Аудио ─────────────────────────────────────────────────
        if is_video_file(file_path):
            logger.info(f"Видеофайл: {Path(file_path).name} → извлекаю аудио")
            extracted_audio_path = extract_audio_from_video(file_path)
            audio_path = extracted_audio_path

        # ── Длительность ──────────────────────────────────────────────────
        duration = get_audio_duration(audio_path)
        logger.info(f"Длительность: {duration:.0f}с ({duration / 60:.1f} мин)")

        # ── Отправка в Deepgram ────────────────────────────────────────────
        with open(audio_path, "rb") as f:
            audio_data = f.read()

        mime_type = "audio/mp3"
        ext = Path(audio_path).suffix.lower().lstrip(".")
        mime_map = {
            "wav": "audio/wav", "mp3": "audio/mp3", "m4a": "audio/mp4",
            "ogg": "audio/ogg", "opus": "audio/ogg", "flac": "audio/flac",
            "webm": "audio/webm", "mp4": "audio/mp4",
        }
        mime_type = mime_map.get(ext, "audio/mp3")

        options = {
            "model": settings.deepgram_model,
            "language": language,
            "punctuate": True,
            "utterances": True,
            "smart_format": True,
        }

        logger.info(f"Отправляю в Deepgram (модель: {settings.deepgram_model}, язык: {language})...")

        # SDK v2 использует asyncio — запускаем через asyncio.run()
        response = asyncio.run(_transcribe_async(audio_data, mime_type, options))

        # ── Парсинг ответа ─────────────────────────────────────────────────
        alternative = response["results"]["channels"][0]["alternatives"][0]
        full_text = alternative.get("transcript", "").strip()

        segments = []
        utterances = response["results"].get("utterances") or []
        for utt in utterances:
            segments.append({
                "start": round(float(utt["start"]), 2),
                "end":   round(float(utt["end"]),   2),
                "text":  utt["transcript"],
            })

        # Fallback: если utterances нет — группируем слова по 10
        if not segments:
            words = alternative.get("words", [])
            chunk_size = 10
            for i in range(0, len(words), chunk_size):
                chunk = words[i:i + chunk_size]
                segments.append({
                    "start": round(float(chunk[0]["start"]), 2),
                    "end":   round(float(chunk[-1]["end"]),  2),
                    "text":  " ".join(w["word"] for w in chunk),
                })

        logger.info(f"Готово: {len(full_text)} символов, {len(segments)} сегментов")

        return TranscriptionResult(
            text=full_text,
            segments=segments,
            duration=duration,
            language=language,
        )

    finally:
        if extracted_audio_path:
            cleanup_temp_files(extracted_audio_path)


async def _transcribe_async(audio_data: bytes, mime_type: str, options: dict) -> dict:
    """Асинхронный вызов Deepgram SDK v2."""
    dg = Deepgram(settings.deepgram_api_key)
    source = {"buffer": audio_data, "mimetype": mime_type}
    response = await dg.transcription.prerecorded(source, options)
    return response
