#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

APP_DIR="/opt/finapp"
BACKUP_DIR="/mnt/finapp-backups"
RECOVERY_FILE="$BACKUP_DIR/finapp-recovery-key.txt.age"
IMAGE="mysql:8.4"
MYSQL_CONTAINER="finapp-restore-check-$$"
WEB_CONTAINER="finapp-restore-web-$$"
TEST_NETWORK="finapp-restore-net-$$"
CONTAINER_CREATED=0
WEB_CONTAINER_CREATED=0
NETWORK_CREATED=0
WORK_DIR=""

cleanup() {
  if [[ "$WEB_CONTAINER_CREATED" -eq 1 ]]; then
    docker rm --force "$WEB_CONTAINER" >/dev/null 2>&1 || true
  fi
  if [[ "$CONTAINER_CREATED" -eq 1 ]]; then
    docker rm --force "$MYSQL_CONTAINER" >/dev/null 2>&1 || true
  fi
  if [[ "$NETWORK_CREATED" -eq 1 ]]; then
    docker network rm "$TEST_NETWORK" >/dev/null 2>&1 || true
  fi
  if [[ -n "$WORK_DIR" && "$WORK_DIR" == /dev/shm/finapp-restore-check.* ]]; then
    rm -rf -- "$WORK_DIR"
  fi
}
trap cleanup EXIT

fail() {
  echo "Erro: $*" >&2
  exit 1
}

if [[ "$(id -u)" -ne 0 ]]; then
  fail "execute este script como root na VM Ubuntu."
fi
if [[ ! -f "$APP_DIR/.env" ]]; then
  fail "não encontrei $APP_DIR/.env."
fi
if ! mountpoint -q "$BACKUP_DIR"; then
  fail "$BACKUP_DIR não está montado."
fi
if [[ ! -r "$RECOVERY_FILE" ]]; then
  fail "não encontrei a chave de recuperação cifrada em $RECOVERY_FILE."
fi
for command in docker age gzip awk find sort tail od tr; do
  command -v "$command" >/dev/null 2>&1 || fail "comando obrigatório não encontrado: $command."
done

MYSQL_DATABASE="$(awk -F= '$1 == "MYSQL_DATABASE" { print substr($0, index($0, "=") + 1); exit }' "$APP_DIR/.env")"
[[ "$MYSQL_DATABASE" =~ ^[A-Za-z0-9_-]+$ ]] || fail "MYSQL_DATABASE ausente ou com formato inesperado em .env."

if [[ $# -gt 1 ]]; then
  fail "uso: bash verify-restore.sh [nome-do-backup.sql.gz.age]"
fi
BACKUP_NAME="${1:-$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'finapp-mysql-*.sql.gz.age' -printf '%f\n' | sort | tail -n 1)}"
[[ "$BACKUP_NAME" =~ ^finapp-mysql-[0-9]{8}T[0-9]{6}Z\.sql\.gz\.age$ ]] || fail "informe o nome de um backup finapp-mysql válido."
BACKUP_PATH="$BACKUP_DIR/$BACKUP_NAME"
[[ -r "$BACKUP_PATH" ]] || fail "backup não encontrado ou sem permissão de leitura: $BACKUP_NAME."
docker image inspect "$IMAGE" >/dev/null 2>&1 || fail "imagem $IMAGE não está disponível localmente; nenhuma imagem será baixada por este teste."
CURRENT_WEB="$(cd "$APP_DIR" && docker compose ps -q web | head -n 1)"
[[ -n "$CURRENT_WEB" ]] || fail "o contêiner atual do aplicativo não está iniciado."
APP_IMAGE="$(docker inspect --format '{{.Image}}' "$CURRENT_WEB")"
docker image inspect "$APP_IMAGE" >/dev/null 2>&1 || fail "a imagem atual da aplicação não está disponível localmente."
if docker container inspect "$MYSQL_CONTAINER" >/dev/null 2>&1; then
  fail "já existe um contêiner com o nome temporário $MYSQL_CONTAINER; nenhum contêiner foi alterado."
fi
if docker container inspect "$WEB_CONTAINER" >/dev/null 2>&1 || docker network inspect "$TEST_NETWORK" >/dev/null 2>&1; then
  fail "já existe um recurso temporário com nome reservado para este teste; nenhum recurso foi alterado."
fi

WORK_DIR="$(mktemp -d /dev/shm/finapp-restore-check.XXXXXX)"
chmod 700 "$WORK_DIR"
echo "Validando backup $BACKUP_NAME em contêineres temporários isolados do banco ativo e da rede externa..."
age --decrypt "$RECOVERY_FILE" > "$WORK_DIR/identity.txt"
chmod 600 "$WORK_DIR/identity.txt"
age --decrypt --identity "$WORK_DIR/identity.txt" "$BACKUP_PATH" | gzip -t

TEST_DB_PASSWORD="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
TEST_ROOT_PASSWORD="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
TEST_DJANGO_KEY="restore-check-$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
docker network create --internal "$TEST_NETWORK" >/dev/null
NETWORK_CREATED=1
docker run --detach \
  --rm \
  --network "$TEST_NETWORK" \
  --network-alias db \
  --name "$MYSQL_CONTAINER" \
  --tmpfs /var/lib/mysql:rw,nosuid,nodev,size=512m \
  --tmpfs /var/run/mysqld:rw,nosuid,nodev,size=64m \
  --env "MYSQL_DATABASE=$MYSQL_DATABASE" \
  --env MYSQL_USER=restorecheck \
  --env "MYSQL_PASSWORD=$TEST_DB_PASSWORD" \
  --env "MYSQL_ROOT_PASSWORD=$TEST_ROOT_PASSWORD" \
  "$IMAGE" >/dev/null
CONTAINER_CREATED=1

READY=0
for attempt in {1..60}; do
  if docker exec "$MYSQL_CONTAINER" sh -ec 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqladmin --protocol=tcp -h 127.0.0.1 --user=root ping --silent' >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 2
done
if [[ "$READY" -ne 1 ]]; then
  docker logs "$MYSQL_CONTAINER" >&2 || true
  fail "o MySQL temporário não iniciou."
fi

if ! age --decrypt --identity "$WORK_DIR/identity.txt" "$BACKUP_PATH" \
  | gzip -dc \
  | docker exec --interactive "$MYSQL_CONTAINER" sh -ec 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql --user=root "$MYSQL_DATABASE"'; then
  fail "não foi possível importar o dump no MySQL temporário. O banco ativo não foi alterado."
fi

TABLE_COUNT="$(docker exec "$MYSQL_CONTAINER" sh -ec 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql --batch --skip-column-names --user=root "$MYSQL_DATABASE" --execute="SHOW TABLES" | wc -l')"
[[ "$TABLE_COUNT" =~ ^[0-9]+$ && "$TABLE_COUNT" -gt 0 ]] || fail "a importação terminou, mas nenhuma tabela foi encontrada."

docker run --detach --rm \
  --network "$TEST_NETWORK" \
  --name "$WEB_CONTAINER" \
  --env "DJANGO_SECRET_KEY=$TEST_DJANGO_KEY" \
  --env DJANGO_DEBUG=false \
  --env DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1 \
  --env DJANGO_CSRF_TRUSTED_ORIGINS= \
  --env DJANGO_FORCE_HTTPS=false \
  --env DJANGO_SECURE_COOKIES=false \
  --env "MYSQL_DATABASE=$MYSQL_DATABASE" \
  --env MYSQL_USER=restorecheck \
  --env "MYSQL_PASSWORD=$TEST_DB_PASSWORD" \
  --env MYSQL_HOST=db \
  --env MYSQL_PORT=3306 \
  "$APP_IMAGE" sh -ec '
    python manage.py check &&
    python manage.py migrate --noinput &&
    python manage.py collectstatic --noinput &&
    python manage.py shell -c "from dashboard.models import FinancialAccount, FinancialMovement; print(\"Registros importados: contas={}, movimentações={}\".format(FinancialAccount.objects.count(), FinancialMovement.objects.count()))" &&
    exec gunicorn finapp.wsgi:application --bind 0.0.0.0:8000 --workers 1
  ' >/dev/null
WEB_CONTAINER_CREATED=1

WEB_READY=0
for attempt in {1..30}; do
  if HTTP_STATUS="$(docker exec "$WEB_CONTAINER" python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/entrar/", timeout=2).status)' 2>/dev/null)" && [[ "$HTTP_STATUS" == "200" ]]; then
    WEB_READY=1
    break
  fi
  sleep 2
done
if [[ "$WEB_READY" -ne 1 ]]; then
  docker logs "$WEB_CONTAINER" >&2 || true
  fail "o aplicativo não respondeu com HTTP 200 após a restauração isolada."
fi
echo "Restauração isolada validada: $TABLE_COUNT tabelas importadas; Django iniciou, aplicou migrações e respondeu HTTP 200. Os contêineres temporários serão removidos agora."
