#!/usr/bin/env sh
# Восстановление из копии: ./deploy/restore.sh backups/vita_store_2026-12-05_0330.sql.gz
# ВНИМАНИЕ: текущие данные в базе будут заменены.
set -eu

[ $# -eq 1 ] || { echo "Использование: $0 файл.sql.gz" >&2; exit 1; }
[ -f "$1" ] || { echo "Файл не найден: $1" >&2; exit 1; }

printf "Заменить текущую базу данными из %s? [yes/no] " "$1"
read -r answer
[ "$answer" = "yes" ] || { echo "Отменено"; exit 1; }

docker compose stop backend vk_bot tg_bot
docker compose exec -T db psql -U vita_user -d postgres -c "DROP DATABASE IF EXISTS vita_store;"
docker compose exec -T db psql -U vita_user -d postgres -c "CREATE DATABASE vita_store;"
gunzip -c "$1" | docker compose exec -T db psql -U vita_user -d vita_store
docker compose start backend vk_bot tg_bot
echo "Восстановлено."
