FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Раньше в образ не попадали миграции и скрипты, поэтому таблицы не создавались.
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
COPY create_admin.py seed_demo.py ./

# uploads создаём заранее: том Docker унаследует владельца папки, и API сможет сохранять фото.
RUN useradd --create-home --uid 1000 appuser && mkdir -p /app/uploads && chown -R appuser /app
USER appuser

EXPOSE 8000

# Сначала обновляем схему БД, затем запускаем API.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
