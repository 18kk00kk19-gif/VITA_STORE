FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./

RUN useradd --create-home --uid 1000 botuser
USER botuser

# Какой бот запускать, задаёт docker-compose (main.py — ВК, tg_bot.py — Telegram).
CMD ["python", "tg_bot.py"]
