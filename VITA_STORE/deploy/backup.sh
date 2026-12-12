#!/usr/bin/env sh
# Резервная копия PostgreSQL. Запускать из папки проекта (где docker-compose.yml).
# Пример для cron (каждый день в 03:30):
#   30 3 * * * cd /opt/vita_store && ./deploy/backup.sh >> backups/backup.log 2>&1
set -eu
umask 077    # в копии данные покупателей: читает только владелец

mkdir -p backups
FILE="backups/vita_store_$(date +%Y-%m-%d_%H%M).sql.gz"

# Сначала в файл, потом gzip: в конвейере ошибка pg_dump осталась бы незамеченной.
DUMP="${FILE%.gz}"
if ! docker compose exec -T db pg_dump -U vita_user vita_store > "$DUMP" || [ ! -s "$DUMP" ]; then
  echo "Ошибка: не удалось создать копию базы" >&2
  rm -f "$DUMP"
  exit 1
fi
gzip "$DUMP"

# Фотографии товаров, загруженные из админки.
PHOTOS="backups/vita_uploads_$(date +%Y-%m-%d_%H%M).tar.gz"
docker compose exec -T backend tar -czf - -C /app uploads > "$PHOTOS"

# Удаляем копии старше 14 дней.
find backups \( -name 'vita_store_*.sql.gz' -o -name 'vita_uploads_*.tar.gz' \) -mtime +14 -delete
echo "Готово: $FILE, $PHOTOS"
