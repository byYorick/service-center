#!/usr/bin/env bash
# Ежедневный бэкап PostgreSQL через make backup + ротация дампов старше 30 дней.
# Идемпотентно: создаёт backups/, не трогает файлы вне шаблона backup_*.sql.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKUP_DIR="${BACKUP_DIR:-backups}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"

mkdir -p "$BACKUP_DIR"

if ! command -v docker >/dev/null 2>&1; then
  echo "backup.sh: docker не найден" >&2
  exit 1
fi

if ! docker compose ps --status running --services 2>/dev/null | grep -qx 'db'; then
  echo "backup.sh: контейнер db не запущен. Сначала: make up" >&2
  exit 1
fi

make backup

# Ротация только наших дампов; чужие файлы в backups/ не удаляются.
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql' -mtime "+${RETENTION_DAYS}" -print -delete \
  | while read -r removed; do
      echo "backup.sh: удалён устаревший дамп: $removed"
    done

echo "backup.sh: готово (retention=${RETENTION_DAYS}d, dir=${BACKUP_DIR})"
