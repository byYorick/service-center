#!/usr/bin/env bash
# Проверка восстановления только на одноразовом стенде CI.
set -euo pipefail

test "${POSTGRES_DB:-}" = sc_browser_ci
test "${CI:-}" = true
bundle="$(realpath -- "$1")"
app_image="$(docker compose images -q api)"
workspace="$(mktemp -d)"
export SC_RESTORE_MEDIA="$workspace/media"
export COMPOSE_FILE="$workspace/compose.yaml"
export COMPOSE_PROJECT_NAME="sc_ci_restore_${GITHUB_RUN_ID:-local}"
export SC_RESTORE_IMAGE="sc-restore-api-$COMPOSE_PROJECT_NAME:ci"

docker image tag "$app_image" "$SC_RESTORE_IMAGE"
cat > "$COMPOSE_FILE" <<'YAML'
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: restore_bootstrap
      POSTGRES_USER: service_center
      POSTGRES_PASSWORD: service_center
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U service_center -d restore_bootstrap"]
      interval: 2s
      timeout: 3s
      retries: 20
    volumes:
      - pgdata:/var/lib/postgresql/data
  api:
    image: ${SC_RESTORE_IMAGE}
    pull_policy: never
    environment:
      DJANGO_SETTINGS_MODULE: config.settings.prod
      SECRET_KEY: django-insecure-ci-isolated-restore-only-placeholder
      DATABASE_URL: postgres://service_center:service_center@db:5432/restore_runtime
      ALLOWED_HOSTS: 127.0.0.1,localhost
    volumes:
      - type: bind
        source: ${SC_RESTORE_MEDIA}
        target: /app/media
        read_only: true
    ports:
      - "127.0.0.1::8000"
volumes:
  pgdata:
YAML
cleanup() {
  result=$?
  if [ "$result" -ne 0 ]; then
    docker compose logs --no-color api db >&2 || true
  fi
  docker compose down >/dev/null || true
  return "$result"
}
trap cleanup EXIT

docker compose up -d --wait --wait-timeout 60 db
if make restore-full FILE="$bundle" RESTORE_DB=restore_bootstrap RESTORE_MEDIA_DIR="$workspace/refused"; then
  printf '%s\n' "Восстановление ошибочно приняло рабочую БД нового проекта" >&2
  exit 1
fi
test ! -e "$workspace/refused"
make restore-full FILE="$bundle" RESTORE_DB=restore_runtime RESTORE_MEDIA_DIR="$SC_RESTORE_MEDIA"

# Резервный комплект закрыт для остальных пользователей, включая UID контейнера.
app_owner="$(docker run --rm --entrypoint sh "$SC_RESTORE_IMAGE" -c 'printf "%s:%s" "$(id -u)" "$(id -g)"')"
sudo chown -R -- "$app_owner" "$SC_RESTORE_MEDIA"
docker compose up -d api
base="http://$(docker compose port api 8000)"
curl --fail --silent --show-error --retry 10 --retry-connrefused --retry-all-errors --retry-delay 2 "$base/api/v1/health/"
response="$(curl --fail --silent --show-error -H "Origin: $base" \
  -H 'X-Requested-With: XMLHttpRequest' -H 'Content-Type: application/json' \
  --data '{"username":"browser_ci","password":"browser-ci-test-password"}' "$base/api/v1/auth/login/")"
token="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["access"])' <<< "$response")"
read_sql() {
  docker compose exec -T db psql -X -v ON_ERROR_STOP=1 -At -F ' ' -U service_center -d restore_runtime -c "$1"
}
get() {
  curl --fail --silent --show-error -H "Authorization: Bearer $token" "$base/api/v1$1" --output "$2"
}
same_hash() {
  printf '%s  %s\n' "$2" "$1" | sha256sum --check
}

read -r order order_file order_hash <<< "$(read_sql 'SELECT order_id, id, sha256 FROM diagnostics_orderattachment ORDER BY id LIMIT 1')"
get "/orders/$order/" "$workspace/order.json"
get "/documents/acceptance_receipt/$order.pdf" "$workspace/receipt.pdf"
test "$(head -c 5 "$workspace/receipt.pdf")" = "%PDF-"
get "/orders/$order/attachments/$order_file/download/" "$workspace/order-media"
same_hash "$workspace/order-media" "$order_hash"

read -r part component_file component_hash <<< "$(read_sql 'SELECT part_id, id, sha256 FROM warehouse_attachment ORDER BY id LIMIT 1')"
get "/parts/$part/attachments/$component_file/download/" "$workspace/component-file"
same_hash "$workspace/component-file" "$component_hash"

read -r case_id revision case_file case_hash <<< "$(read_sql 'SELECT r.case_id, f.revision_id, f.id, f.sha256 FROM knowledge_repaircasefile f JOIN knowledge_repaircaserevision r ON r.id=f.revision_id ORDER BY f.id LIMIT 1')"
get "/repair-cases/$case_id/revisions/$revision/files/$case_file/download/" "$workspace/case-file"
same_hash "$workspace/case-file" "$case_hash"

read -r library_id library_digest <<< "$(read_sql 'SELECT id, digest FROM knowledge_librarydocument WHERE storage_key IS NOT NULL ORDER BY id LIMIT 1')"
test -n "$library_id"
get "/library/$library_id/file/" "$workspace/library-file"
same_hash "$workspace/library-file" "$library_digest"

read -r board photo photo_hash <<< "$(read_sql 'SELECT board_id, id, sha256 FROM equipment_boardimage ORDER BY id LIMIT 1')"
get "/board-revisions/$board/photos/$photo/" "$workspace/board-photo"
same_hash "$workspace/board-photo" "$photo_hash"
get "/board-revisions/$board/photos/$photo/markers/" "$workspace/board-markers.json"
printf '%s\n' "Проверено восстановленное приложение в отдельном проекте Compose."
