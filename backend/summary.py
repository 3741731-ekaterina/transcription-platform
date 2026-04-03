"""
summary.py — Генерация краткого содержания транскрипции через GPT-4o-mini.

НЕОБЯЗАТЕЛЬНАЯ функция: работает только если задан OPENAI_API_KEY в .env.
Транскрипция работает без него (локальный Whisper).

Если API-ключ не задан — generate_summary() вернёт None,
и main.py просто не включит блок резюме в ответ.
"""

import logging
from typing import Optional

import openai

from config import settings

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Промпты по языкам
# ─────────────────────────────────────────────────────────────────────────────

# Промпт написан в виде системного сообщения + пользовательского запроса.
# Такой подход даёт GPT более точный контекст задачи.

SYSTEM_PROMPTS = {
    "ru": (
        "Ты — эксперт по анализу и конспектированию текстов. "
        "Твоя задача — создать краткое, информативное резюме транскрипции. "
        "Пиши на русском языке. Будь точен и лаконичен."
    ),
    "en": (
        "You are an expert at analyzing and summarizing texts. "
        "Your task is to create a concise, informative summary of the transcription. "
        "Write in English. Be accurate and concise."
    ),
}

USER_PROMPTS = {
    "ru": (
        "Прочитай транскрипцию и составь краткое содержание.\n\n"
        "Требования:\n"
        "- Длина: 3–5 предложений\n"
        "- Включи: главную тему, ключевые мысли, выводы (если есть)\n"
        "- Не используй маркированные списки — только связный текст\n"
        "- Не начинай с «Транскрипция содержит» или «В данном тексте»\n\n"
        "Транскрипция:\n{text}\n\n"
        "Краткое содержание:"
    ),
    "en": (
        "Read the transcription and write a concise summary.\n\n"
        "Requirements:\n"
        "- Length: 3-5 sentences\n"
        "- Include: main topic, key ideas, conclusions (if any)\n"
        "- Use coherent text, no bullet points\n"
        "- Do not start with 'The transcription contains' or 'In this text'\n\n"
        "Transcription:\n{text}\n\n"
        "Summary:"
    ),
}

# Максимальное кол-во символов текста, передаваемых в GPT
# ~50 000 символов ≈ 60–90 минут разговора
MAX_TEXT_CHARS = 50_000

# Минимальная длина текста, для которого имеет смысл делать резюме
MIN_TEXT_CHARS = 50


def generate_summary(text: str, language: str = "ru") -> Optional[str]:
    """
    Генерирует краткое содержание транскрипции через GPT-4o-mini.

    Параметры:
      text     — полный текст транскрипции
      language — код языка ('ru' или 'en')

    Возвращает строку с резюме или None, если API-ключ не задан.
    """
    if not settings.openai_api_key:
        logger.info("OPENAI_API_KEY не задан — пропускаю генерацию резюме")
        return None

    # Слишком короткий текст — резюме не нужно
    if not text or len(text.strip()) < MIN_TEXT_CHARS:
        logger.info("Текст слишком короткий для резюме")
        return "Текст слишком короткий для составления краткого содержания."

    # Обрезаем очень длинные тексты
    truncated_text = text
    if len(text) > MAX_TEXT_CHARS:
        truncated_text = text[:MAX_TEXT_CHARS]
        truncated_text += "\n\n[...текст сокращён для обработки...]"
        logger.info(
            f"Текст обрезан: {len(text)} → {MAX_TEXT_CHARS} символов"
        )

    # Выбираем промпты по языку (fallback на русский)
    lang_key = language if language in SYSTEM_PROMPTS else "ru"
    system_prompt = SYSTEM_PROMPTS[lang_key]
    user_prompt = USER_PROMPTS[lang_key].format(text=truncated_text)

    logger.info(
        f"Генерирую резюме: {len(truncated_text)} символов, "
        f"язык={lang_key}, модель={settings.summary_model}"
    )

    client = openai.OpenAI(api_key=settings.openai_api_key)

    response = client.chat.completions.create(
        model=settings.summary_model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
        temperature=0.3,    # низкая температура → более предсказуемый результат
        max_tokens=600,     # ~400–500 слов достаточно для 3–5 предложений
    )

    summary = response.choices[0].message.content.strip()

    logger.info(
        f"Резюме готово: {len(summary)} символов, "
        f"использовано токенов: {response.usage.total_tokens}"
    )

    return summary
