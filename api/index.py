"""
api/index.py — Точка входа для Vercel.

Vercel ищет FastAPI/ASGI приложение в переменной `app` этого файла.
Добавляем backend/ в sys.path чтобы импорты работали.
"""

import sys
import os

# Добавляем папку backend/ в путь поиска модулей
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

# Импортируем готовое FastAPI приложение из backend/main.py
from main import app  # noqa: F401, E402
