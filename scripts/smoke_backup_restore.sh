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

newest="$(make --no-print-directory backup)"
[ -f "$newest" ] || fail "файл дампа не найден: $newest"

size="$(wc -c < "$newest" | tr -d ' ')"
[ "$size" -ge "$MIN_BYTES" ] || fail "дамп слишком маленький (${size} байт): $newest"

header="$(head -n 20 "$newest")"
if ! grep -qi 'PostgreSQL database dump' <<< "$header"; then
  fail "нет заголовка дампа PostgreSQL: $newest"
fi

echo "backup-smoke: OK — ${newest} (${size} байт)"
echo "backup-smoke: полный restore не выполнялся (намеренно)"
