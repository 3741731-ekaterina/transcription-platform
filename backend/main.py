"""
main.py — FastAPI приложение. Точка входа платформы.

Роуты:
  GET  /           → отдаёт frontend/index.html
  GET  /health     → проверка состояния сервера
  POST /api/transcribe → принимает файл, возвращает транскрипцию

Запуск:
  python main.py
  # или
  uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import asyncio
import logging
import uuid
from pathlib import Path

import aiofiles
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config import settings
from summary import generate_summary
from transcription import transcribe_file
from utils import cleanup_temp_files, ensure_temp_dir, validate_file

# ─────────────────────────────────────────────────────────────────────────────
# Логирование
# ─────────────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# FastAPI приложение
# ─────────────────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Transcription Platform",
    description="Транскрипция аудио и видео с поддержкой русского языка",
    version="1.0.0",
)

# CORS — позволяет фронтенду обращаться к API (в т.ч. при локальной разработке)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)

# Ищем frontend/index.html — работает и локально, и на Vercel
# Проверяем несколько возможных путей
_POSSIBLE_FRONTEND_DIRS = [
    Path(__file__).parent.parent / "frontend",   # локально: backend/../frontend
    Path(__file__).parent / ".." / "frontend",   # на Vercel: api/../frontend
    Path("/var/task/frontend"),                   # Vercel Lambda root
]
FRONTEND_DIR = next(
    (p for p in _POSSIBLE_FRONTEND_DIRS if (p / "index.html").exists()),
    Path(__file__).parent.parent / "frontend",   # fallback
)

# ─────────────────────────────────────────────────────────────────────────────
# Роуты
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def serve_frontend():
    """Отдаёт веб-интерфейс (index.html)."""
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return HTMLResponse(content=index_path.read_text(encoding="utf-8"))
    return JSONResponse(
        {"message": "Transcription Platform API", "docs": "/docs"},
        status_code=200,
    )


@app.get("/health")
async def health_check():
    """
    Проверка состояния сервера.
    Возвращает статус и версию — удобно для мониторинга.
    """
    return {
        "status": "ok",
        "version": "1.0.0",
        "openai_key_set": bool(settings.openai_api_key),
    }


@app.post("/api/transcribe")
async def transcribe_endpoint(
    file: UploadFile = File(..., description="Аудио или видео файл"),
    language: str = Form(
        default="ru",
        description="Язык аудио: ru, en, de, fr, ...",
    ),
    with_summary: bool = Form(
        default=True,
        description="Генерировать краткое содержание",
    ),
    with_timestamps: bool = Form(
        default=True,
        description="Включить таймкоды в ответ",
    ),
):
    """
    Основной эндпоинт транскрипции.

    Принимает файл через multipart/form-data.
    Возвращает JSON с текстом, таймкодами и кратким содержанием.

    Пример curl:
      curl -X POST http://localhost:8000/api/transcribe \\
        -F "file=@meeting.mp4" \\
        -F "language=ru" \\
        -F "with_summary=true"
    """
    temp_file_path = None

    try:
        # ── Шаг 1: Валидация ────────────────────────────────────────────
        await validate_file(file)

        # ── Шаг 2: Сохранение во временный файл ─────────────────────────
        ensure_temp_dir()

        original_ext = Path(file.filename).suffix.lower()
        temp_filename = f"{uuid.uuid4()}{original_ext}"
        temp_file_path = Path(settings.temp_dir) / temp_filename

        logger.info(
            f"Загружен файл: {file.filename!r} → сохраняю как {temp_filename}"
        )

        # aiofiles позволяет записывать файл асинхронно (не блокирует сервер)
        async with aiofiles.open(temp_file_path, "wb") as f:
            content = await file.read()
            await f.write(content)

        logger.info(
            f"Файл сохранён: {len(content) / 1024 / 1024:.2f} МБ"
        )

        # ── Шаг 3: Транскрипция ──────────────────────────────────────────
        # transcribe_file — синхронная функция (OpenAI SDK не async).
        # asyncio.to_thread запускает её в пуле потоков, не блокируя сервер.
        logger.info("Запускаю транскрипцию...")
        result = await asyncio.to_thread(
            transcribe_file, str(temp_file_path), language
        )

        # ── Шаг 4: Краткое содержание ────────────────────────────────────
        summary = None
        if with_summary and result.text:
            logger.info("Генерирую краткое содержание...")
            summary = await asyncio.to_thread(
                generate_summary, result.text, language
            )

        # ── Шаг 5: Формируем ответ ───────────────────────────────────────
        response_data = {
            "success": True,
            "filename": file.filename,
            "language": language,
            "duration_seconds": round(result.duration, 1),
            "text": result.text,
            "summary": summary,
        }

        # Добавляем таймкоды только если они запрошены
        if with_timestamps and result.segments:
            response_data["segments"] = [
                {
                    "start": seg["start"],
                    "end":   seg["end"],
                    "text":  seg["text"].strip(),
                }
                for seg in result.segments
                if seg["text"].strip()  # убираем пустые сегменты
            ]
        else:
            response_data["segments"] = []

        logger.info(
            f"Готово: {len(result.text)} символов, "
            f"{len(response_data['segments'])} сегментов"
        )

        return JSONResponse(content=response_data)

    except HTTPException:
        # HTTPException (валидация) — пробрасываем как есть
        raise

    except ValueError as e:
        # ValueError обычно означает проблему с конфигурацией (нет API ключа)
        logger.error(f"Ошибка конфигурации: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    except Exception as e:
        # Всё остальное — неожиданная ошибка
        logger.error(f"Неожиданная ошибка при транскрипции: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка при обработке файла: {str(e)}",
        )

    finally:
        # Удаляем загруженный файл в любом случае (очищаем диск)
        if temp_file_path and Path(str(temp_file_path)).exists():
            cleanup_temp_files(str(temp_file_path))
            logger.info("Временный файл удалён")


# ─────────────────────────────────────────────────────────────────────────────
# Запуск
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    logger.info("Запускаю Transcription Platform на http://localhost:8000")
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,   # автоперезагрузка при изменении кода (для разработки)
    )
