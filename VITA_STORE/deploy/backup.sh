#!/usr/bin/env sh
# Резервная копия PostgreSQL. Запускать из папки проекта (где docker-compose.yml).
# Пример для cron (каждый день в 03:30):
#   30 3 * * * cd /opt/vita_store && ./deploy/backup.sh >> backups/backup.log 2>&1
set -eu

mkdir -p backups
FILE="backups/vita_store_$(date +%Y-%m-%d_%H%M).sql.gz"

docker compose exec -T db pg_dump -U vita_user vita_store | gzip > "$FILE"

# Проверяем, что копия не пустая, и удаляем копии старше 14 дней.
if [ ! -s "$FILE" ]; then
  echo "Ошибка: резервная копия пуста" >&2
  rm -f "$FILE"
  exit 1
fi

find backups -name 'vita_store_*.sql.gz' -mtime +14 -delete
echo "Готово: $FILE"
