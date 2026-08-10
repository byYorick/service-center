#!/usr/bin/env bash
# Smoke: убедиться, что make backup создаёт непустой SQL-дамп с заголовком pg_dump.
# Полный restore в CI не выполняется (опасно для данных). Skip, если нет docker / db.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

BACKUP_DIR="${BACKUP_DIR:-backups}"
MIN_BYTES="${MIN_BYTES:-64}"

skip() {
  echo "backup-smoke: SKIP — $1"
  exit 0
}

fail() {
  echo "backup-smoke: FAIL — $1" >&2
  exit 1
}

command -v docker >/dev/null 2>&1 || skip "docker не установлен"
command -v make >/dev/null 2>&1 || skip "make не установлен"

if ! docker compose ps --status running --services 2>/dev/null | grep -qx 'db'; then
  skip "контейнер db не запущен (make up)"
fi

before="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql' 2>/dev/null | wc -l | tr -d ' ')"
make backup
after_list="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql' -printf '%T@ %p\n' 2>/dev/null | sort -nr)"
newest="$(printf '%s\n' "$after_list" | head -n1 | cut -d' ' -f2-)"

[ -n "$newest" ] || fail "дамп не создан в ${BACKUP_DIR}/"
[ -f "$newest" ] || fail "файл дампа не найден: $newest"

size="$(wc -c < "$newest" | tr -d ' ')"
[ "$size" -ge "$MIN_BYTES" ] || fail "дамп слишком маленький (${size} байт): $newest"

# Заголовок pg_dump (plain SQL): комментарий PostgreSQL database dump
if ! head -n 20 "$newest" | grep -Eqi 'PostgreSQL database dump|pg_dump'; then
  # Допускаем также чистый SQL без стандартного баннера (редко), но тогда ждём CREATE/SET
  if ! head -n 50 "$newest" | grep -Eqi '^(SET |CREATE |--)'; then
    fail "файл не похож на SQL-дамп pg_dump: $newest"
  fi
fi

after="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql' 2>/dev/null | wc -l | tr -d ' ')"
echo "backup-smoke: OK — ${newest} (${size} байт; файлов было ${before}, стало ${after})"
echo "backup-smoke: полный restore не выполнялся (намеренно)"
