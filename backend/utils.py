"""
utils.py — Вспомогательные функции:
  - валидация загружаемых файлов
  - извлечение аудио из видео через FFmpeg
  - разбивка длинных аудио на чанки
  - форматирование таймкодов
  - очистка временных файлов
"""

import json
import logging
import subprocess
from pathlib import Path
from typing import List, Tuple

from fastapi import HTTPException, UploadFile

from config import settings

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Временная папка
# ─────────────────────────────────────────────────────────────────────────────

def ensure_temp_dir() -> None:
    """Создаёт временную папку для файлов, если её ещё нет."""
    Path(settings.temp_dir).mkdir(parents=True, exist_ok=True)


# ─────────────────────────────────────────────────────────────────────────────
# Валидация файла
# ─────────────────────────────────────────────────────────────────────────────

async def validate_file(file: UploadFile) -> None:
    """
    Проверяет загружаемый файл:
    1. Наличие имени файла
    2. Расширение входит в список допустимых форматов
    3. Размер не превышает MAX_FILE_SIZE_MB

    Бросает HTTPException при ошибке.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="Файл не содержит имени.")

    ext = Path(file.filename).suffix.lower().lstrip(".")
    if ext not in settings.allowed_formats:
        allowed = ", ".join(f".{f}" for f in settings.allowed_formats)
        raise HTTPException(
            status_code=400,
            detail=f"Формат .{ext} не поддерживается. Допустимые форматы: {allowed}",
        )

    # Определяем размер: ищем конец файла, затем возвращаем указатель в начало
    file.file.seek(0, 2)       # seek to end
    file_size = file.file.tell()
    file.file.seek(0)          # reset to start

    if file_size > settings.max_file_size_bytes:
        size_mb = file_size / 1024 / 1024
        raise HTTPException(
            status_code=413,
            detail=(
                f"Файл слишком большой: {size_mb:.1f} МБ. "
                f"Максимум: {settings.max_file_size_mb} МБ."
            ),
        )


# ─────────────────────────────────────────────────────────────────────────────
# Определение типа файла
# ─────────────────────────────────────────────────────────────────────────────

def is_video_file(file_path: str) -> bool:
    """Возвращает True, если файл является видео."""
    ext = Path(file_path).suffix.lower().lstrip(".")
    return ext in settings.video_formats


# ─────────────────────────────────────────────────────────────────────────────
# FFmpeg: извлечение аудио из видео
# ─────────────────────────────────────────────────────────────────────────────

def extract_audio_from_video(video_path: str) -> str:
    """
    Извлекает аудио дорожку из видеофайла с помощью FFmpeg.

    Параметры конвертации:
      -vn           — убирает видео
      -acodec mp3   — кодек MP3 (понимает Whisper)
      -ar 16000     — частота дискретизации 16 кГц (оптимально для Whisper)
      -ac 1         — моно (уменьшает размер файла в 2 раза)
      -q:a 4        — качество VBR (приемлемое для речи)

    Возвращает путь к извлечённому .mp3 файлу.
    """
    audio_path = str(Path(video_path).with_suffix(".extracted.mp3"))

    logger.info(f"FFmpeg: извлекаю аудио из {Path(video_path).name}")

    result = subprocess.run(
        [
            "ffmpeg",
            "-i", video_path,
            "-vn",
            "-acodec", "libmp3lame",
            "-ar", "16000",
            "-ac", "1",
            "-q:a", "4",
            "-y",           # перезаписать если существует
            audio_path,
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        logger.error(f"FFmpeg stderr: {result.stderr}")
        raise RuntimeError(
            f"Не удалось извлечь аудио из видео. "
            f"Убедитесь, что FFmpeg установлен. Ошибка: {result.stderr[-300:]}"
        )

    logger.info(f"Аудио извлечено: {audio_path}")
    return audio_path


# ─────────────────────────────────────────────────────────────────────────────
# FFprobe: длительность аудио
# ─────────────────────────────────────────────────────────────────────────────

def get_audio_duration(audio_path: str) -> float:
    """
    Возвращает длительность аудио в секундах через FFprobe.
    При ошибке возвращает 0.0 (не прерываем обработку).
    """
    result = subprocess.run(
        [
            "ffprobe",
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            audio_path,
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode != 0:
        logger.warning(f"FFprobe не смог определить длительность: {audio_path}")
        return 0.0

    try:
        data = json.loads(result.stdout)
        return float(data.get("format", {}).get("duration", 0.0))
    except (json.JSONDecodeError, ValueError):
        return 0.0


# ─────────────────────────────────────────────────────────────────────────────
# FFmpeg: разбивка на чанки
# ─────────────────────────────────────────────────────────────────────────────

def split_audio_into_chunks(audio_path: str) -> List[Tuple[str, float]]:
    """
    Разбивает аудиофайл на чанки по CHUNK_DURATION_SECONDS секунд.

    Зачем это нужно:
      Whisper API принимает файлы до 25 МБ.
      1 час MP3 (128 kbps) ≈ 57 МБ → не пройдёт.
      Разбиваем на 10-минутные куски (~9 МБ каждый) → проходит.

    Возвращает список кортежей: (путь_к_чанку, смещение_в_секундах).
    Смещение нужно для коррекции таймкодов при склейке.

    Если файл короче одного чанка — возвращает [(audio_path, 0.0)].
    """
    chunk_duration = settings.chunk_duration_seconds
    duration = get_audio_duration(audio_path)

    # Файл помещается в один чанк — не разбиваем
    if duration == 0.0 or duration <= chunk_duration:
        logger.info(f"Файл {duration:.0f}с — разбивка не нужна")
        return [(audio_path, 0.0)]

    total_chunks = int(duration / chunk_duration) + 1
    logger.info(
        f"Разбиваю {duration:.0f}с на {total_chunks} чанков по {chunk_duration}с"
    )

    chunks: List[Tuple[str, float]] = []
    start = 0.0
    chunk_index = 0

    while start < duration:
        chunk_path = f"{audio_path}_chunk_{chunk_index:03d}.mp3"

        result = subprocess.run(
            [
                "ffmpeg",
                "-i", audio_path,
                "-ss", str(start),          # начало сегмента
                "-t", str(chunk_duration),  # длительность
                "-acodec", "libmp3lame",
                "-ar", "16000",
                "-ac", "1",
                "-q:a", "4",
                "-y",
                chunk_path,
            ],
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            logger.error(f"FFmpeg chunk error: {result.stderr}")
            raise RuntimeError(
                f"Ошибка при нарезке чанка {chunk_index}: {result.stderr[-300:]}"
            )

        chunks.append((chunk_path, start))
        start += chunk_duration
        chunk_index += 1

    logger.info(f"Создано {len(chunks)} чанков")
    return chunks


# ─────────────────────────────────────────────────────────────────────────────
# Форматирование
# ─────────────────────────────────────────────────────────────────────────────

def format_timestamp(seconds: float) -> str:
    """
    Конвертирует секунды в читаемый формат таймкода.
    Примеры: 75.3 → "01:15", 3680.0 → "01:01:20"
    """
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60

    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_transcription_with_timestamps(segments: List[dict]) -> str:
    """
    Форматирует список сегментов в читаемый текст с таймкодами.

    Пример вывода:
      [00:00] Добрый день, сегодня мы обсудим...
      [01:23] Первый вопрос касается планов на квартал.
    """
    lines = []
    for seg in segments:
        ts = format_timestamp(seg["start"])
        text = seg["text"].strip()
        if text:
            lines.append(f"[{ts}] {text}")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# Очистка временных файлов
# ─────────────────────────────────────────────────────────────────────────────

def cleanup_temp_files(*paths: str) -> None:
    """Удаляет указанные временные файлы. Ошибки при удалении не критичны."""
    for path in paths:
        if not path:
            continue
        try:
            p = Path(path)
            if p.exists():
                p.unlink()
                logger.debug(f"Удалён временный файл: {path}")
        except Exception as e:
            logger.warning(f"Не удалось удалить {path}: {e}")
