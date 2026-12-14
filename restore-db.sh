#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

APP_DIR="/opt/finapp"
BACKUP_DIR="/mnt/finapp-backups"
KEY_DIR="/root/.config/finapp"
KEY_FILE="$KEY_DIR/backup-identity.txt"
LOCK_FILE="/var/lock/finapp-restore.lock"
BACKUP_PATTERN="finapp-mysql-*.sql.gz.age"

VERIFY_ONLY=0
SELECTED_ARG=""
SELECTED_BACKUP=""
SQL_TMP=""
SAFETY_SQL=""
ROLLBACK_SQL=""
TEMP_DB=""
APP_STOPPED=0
HEALTH_HOST="127.0.0.1"

log() {
  echo "$(date '+%Y-%m-%d %H:%M:%S %Z') $*"
}

fail() {
  echo "Erro: $*" >&2
  exit 1
}

usage() {
  cat <<'USAGE'
Uso:
  restore-db.sh                  restauração real, com confirmação
  restore-db.sh --verify-only    testa a importação em banco temporário
  restore-db.sh <backup>         restauração real de um arquivo específico
  restore-db.sh --verify-only <backup>

O modo --verify-only cria um banco temporário, importa o mesmo SQL e o remove
ao final. Ele não para a aplicação nem altera o banco ativo.
USAGE
}

cleanup() {
  local status=$?

  if [[ -n "$TEMP_DB" ]]; then
    printf 'DROP DATABASE IF EXISTS `%s`;\n' "$TEMP_DB" | mysql_admin >/dev/null 2>&1 || true
    TEMP_DB=""
  fi

  if [[ "$APP_STOPPED" -eq 1 ]]; then
    log "Reiniciando web e proxy após a saída..."
    docker compose start web proxy >/dev/null 2>&1 || true
    APP_STOPPED=0
  fi

  local file
  for file in "$SQL_TMP" "$SAFETY_SQL" "$ROLLBACK_SQL"; do
    if [[ -n "$file" ]]; then
      rm -f -- "$file"
    fi
  done

  exit "$status"
}
trap cleanup EXIT

mysql_admin() {
  docker compose exec -T db sh -ec \
    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --default-character-set=utf8mb4 --user=root "$@"' sh "$@"
}

mysql_query() {
  local db="$1"
  shift
  docker compose exec -T -e TARGET_DB="$db" db sh -ec \
    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --default-character-set=utf8mb4 --user=root --batch --skip-column-names "$TARGET_DB" "$@"' sh "$@"
}

mysql_import() {
  local db="$1"
  local file="$2"
  docker compose exec -T -e TARGET_DB="$db" db sh -ec \
    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --default-character-set=utf8mb4 --user=root "$TARGET_DB"' < "$file"
}

read_env() {
  local key="$1"
  awk -F= -v key="$key" '
    {
      k = $1
      sub(/^export[[:space:]]+/, "", k)
      if (k == key) {
        sub(/^[^=]*=/, "")
        gsub(/^"|"$/, "")
        sub(/\r$/, "")
        print
        exit
      }
    }
  ' "$APP_DIR/.env"
}

db_is_up() {
  docker compose exec -T db sh -ec \
    'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysqladmin --protocol=tcp -h 127.0.0.1 --user=root ping --silent' \
    >/dev/null 2>&1
}

restore_database() {
  local db="$1"
  local sql_file="$2"
  local table_count

  printf 'DROP DATABASE IF EXISTS `%s`;\nCREATE DATABASE `%s` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n' \
    "$db" "$db" | mysql_admin \
    || return 1

  mysql_import "$db" "$sql_file" || return 1

  table_count="$(mysql_query "$db" -e \
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE();")" \
    || return 1

  [[ "$table_count" =~ ^[0-9]+$ ]] && (( table_count > 0 )) || return 1
  log "Importação concluída em '$db' com $table_count tabelas."
}

rollback_from_safety() {
  [[ -s "$SAFETY_SQL" ]] || return 1

  log "Restaurando o snapshot de segurança..."
  docker compose stop web proxy >/dev/null 2>&1 || true
  APP_STOPPED=1

  ROLLBACK_SQL="$(mktemp /var/tmp/finapp-rollback.XXXXXX)"
  gzip -dc "$SAFETY_SQL" > "$ROLLBACK_SQL" || return 1
  [[ -s "$ROLLBACK_SQL" ]] || return 1

  restore_database "$MYSQL_DATABASE" "$ROLLBACK_SQL" || return 1

  docker compose start web proxy >/dev/null 2>&1 || true
  APP_STOPPED=0
  log "Snapshot de segurança restaurado."
}

run_django() {
  docker compose run --rm --no-deps web python manage.py "$@"
}

wait_for_http() {
  local attempt status
  for attempt in {1..30}; do
    status="$(docker compose exec -T -e HEALTH_HOST="$HEALTH_HOST" web python -c \
      'import os; from urllib.request import Request, urlopen; req = Request("http://127.0.0.1:8000/entrar/", headers={"X-Forwarded-Proto": "https", "Host": os.environ.get("HEALTH_HOST", "127.0.0.1")}); print(urlopen(req, timeout=3).status)' \
      2>/dev/null || true)"
    if [[ "$status" == "200" ]]; then
      return 0
    fi
    sleep 2
  done
  return 1
}

list_backups() {
  find "$BACKUP_DIR" -maxdepth 1 -type f -name "$BACKUP_PATTERN" | sort -r
}

select_backup() {
  local -a backups=()
  local choice

  if [[ -n "$SELECTED_ARG" ]]; then
    if [[ "$SELECTED_ARG" == */* ]]; then
      SELECTED_BACKUP="$SELECTED_ARG"
    else
      SELECTED_BACKUP="$BACKUP_DIR/$SELECTED_ARG"
    fi
    [[ -r "$SELECTED_BACKUP" ]] || fail "backup não encontrado ou sem leitura: $SELECTED_BACKUP"
    [[ "$(basename "$SELECTED_BACKUP")" =~ ^finapp-mysql-[0-9]{8}T[0-9]{6}Z\.sql\.gz\.age$ ]] \
      || fail "o arquivo informado não é um backup finapp-mysql válido."
    return 0
  fi

  mapfile -t backups < <(list_backups)
  [[ ${#backups[@]} -gt 0 ]] || fail "nenhum backup encontrado em $BACKUP_DIR."

  if [[ "$VERIFY_ONLY" -eq 1 ]]; then
    SELECTED_BACKUP="${backups[0]}"
    return 0
  fi

  echo "Backups disponíveis em $BACKUP_DIR:"
  local i
  for i in "${!backups[@]}"; do
    echo "  [$i] $(basename "${backups[$i]}")"
  done

  read -rp "Digite o número do backup para restaurar: " choice
  [[ "$choice" =~ ^[0-9]+$ ]] && (( choice >= 0 && choice < ${#backups[@]} )) \
    || fail "escolha inválida."
  SELECTED_BACKUP="${backups[$choice]}"
}

prepare_sql() {
  local free_kb

  free_kb="$(df -Pk /var/tmp | awk 'NR == 2 { print $4 }')"
  [[ "$free_kb" =~ ^[0-9]+$ ]] || fail "não foi possível verificar o espaço livre em /var/tmp."
  (( free_kb >= 1048576 )) || fail "menos de 1 GB livre em /var/tmp; libere espaço antes de restaurar."

  SQL_TMP="$(mktemp /var/tmp/finapp-restore.XXXXXX)"
  log "Descriptografando e descomprimindo $(basename "$SELECTED_BACKUP")..."
  age --decrypt --identity "$KEY_FILE" "$SELECTED_BACKUP" | gzip -dc > "$SQL_TMP" \
    || fail "não foi possível descriptografar ou descomprimir o backup."

  [[ -s "$SQL_TMP" ]] || fail "o SQL restaurado está vazio."
  grep -q 'CREATE TABLE' "$SQL_TMP" || fail "o SQL não contém CREATE TABLE; o arquivo parece incompleto."

  # Proteção do modo --verify-only e da importação em banco temporário:
  # um dump com USE/CREATE DATABASE poderia escrever no banco ativo.
  if grep -Eiq '^[[:space:]]*(USE|CREATE[[:space:]]+DATABASE|DROP[[:space:]]+DATABASE)([[:space:]]|;|$)' "$SQL_TMP"; then
    fail "o SQL contém comandos de troca/criação de banco; use um dump gerado pelo backup-db.sh."
  fi

  local sql_kb
  sql_kb="$(du -k "$SQL_TMP" | cut -f1)"
  [[ "$sql_kb" =~ ^[0-9]+$ ]] || fail "não foi possível medir o SQL restaurado."
  (( free_kb >= sql_kb * 2 )) \
    || fail "espaço livre insuficiente em /var/tmp para importar com segurança (SQL: ${sql_kb} KB, livre: ${free_kb} KB)."

  log "Backup lido com sucesso ($(du -h "$SQL_TMP" | cut -f1) de SQL)."
}

make_safety_snapshot() {
  SAFETY_SQL="$(mktemp /var/tmp/finapp-safety.XXXXXX)"
  log "Gerando snapshot de segurança do banco atual..."
  docker compose exec -T -e TARGET_DB="$MYSQL_DATABASE" db sh -ec \
    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysqldump --single-transaction --quick --skip-lock-tables --no-tablespaces --routines --triggers --events --default-character-set=utf8mb4 --user=root "$TARGET_DB"' \
    | gzip -c > "$SAFETY_SQL" \
    || fail "não foi possível gerar o snapshot de segurança."

  [[ -s "$SAFETY_SQL" ]] || fail "o snapshot de segurança ficou vazio."
  gzip -t "$SAFETY_SQL" || fail "o snapshot de segurança está corrompido."
  log "Snapshot de segurança validado."
}

# --- Validações iniciais -----------------------------------------------------

while [[ $# -gt 0 ]]; do
  case "$1" in
    --verify-only)
      VERIFY_ONLY=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      usage >&2
      fail "opção desconhecida: $1"
      ;;
    *)
      [[ -z "$SELECTED_ARG" ]] || { usage >&2; fail "informe apenas um backup."; }
      SELECTED_ARG="$1"
      ;;
  esac
  shift
done

if [[ "$(id -u)" -ne 0 ]]; then
  fail "execute este script como root."
fi

[[ -f "$APP_DIR/compose.yaml" ]] || fail "não encontrei a aplicação em $APP_DIR."
[[ -f "$APP_DIR/.env" ]] || fail "não encontrei $APP_DIR/.env."
mountpoint -q "$BACKUP_DIR" || fail "a pasta $BACKUP_DIR não está montada."
[[ -r "$KEY_FILE" ]] || fail "chave privada de backup não encontrada em $KEY_FILE."

for command in age gzip docker find sort awk stat df du mktemp; do
  command -v "$command" >/dev/null 2>&1 || fail "comando obrigatório não encontrado: $command."
done

cd "$APP_DIR"

MYSQL_DATABASE="$(read_env MYSQL_DATABASE)"
[[ "$MYSQL_DATABASE" =~ ^[A-Za-z0-9_][A-Za-z0-9_-]*$ ]] \
  || fail "MYSQL_DATABASE ausente ou com formato inesperado em .env."

HEALTH_HOST="$(read_env DJANGO_ALLOWED_HOSTS | cut -d, -f1)"
[[ -n "$HEALTH_HOST" ]] || HEALTH_HOST="127.0.0.1"

if command -v flock >/dev/null 2>&1; then
  exec 9>"$LOCK_FILE"
  flock -n 9 || fail "outra restauração já está em andamento."
fi

if ! docker compose ps --status running --services | grep -qx db; then
  log "Iniciando o serviço de banco..."
  docker compose up -d db >/dev/null
fi

DB_READY=0
for attempt in {1..60}; do
  if db_is_up; then
    DB_READY=1
    break
  fi
  sleep 2
done
[[ "$DB_READY" -eq 1 ]] || fail "o MySQL não respondeu a tempo."

select_backup
log "Backup selecionado: $(basename "$SELECTED_BACKUP")"
prepare_sql

if [[ "$VERIFY_ONLY" -eq 1 ]]; then
  TEMP_DB="${MYSQL_DATABASE:0:40}_verify_$$"
  log "Validando em banco temporário '$TEMP_DB' (o banco ativo não será alterado)..."
  restore_database "$TEMP_DB" "$SQL_TMP" \
    || fail "a importação de validação falhou."

  MYSQL_USER="$(read_env MYSQL_USER)"
  [[ -n "$MYSQL_USER" ]] || fail "MYSQL_USER ausente no .env."
  log "Concedendo privilégios ao usuário '$MYSQL_USER' no banco temporário..."
  docker compose exec -T db sh -ec \
    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --default-character-set=utf8mb4 --user=root -e "GRANT ALL PRIVILEGES ON \`$1\`.* TO \`$2\`@\`%\`; FLUSH PRIVILEGES;"' \
    sh "$TEMP_DB" "$MYSQL_USER" \
    || fail "não foi possível conceder privilégios no banco temporário."

  if [[ -n "$(docker compose images -q web 2>/dev/null)" ]]; then
    docker compose run --rm --no-deps -e MYSQL_DATABASE="$TEMP_DB" web \
      python manage.py shell -c \
      "from dashboard.models import FinancialMovement; print('Movimentações lidas:', FinancialMovement.objects.count())" \
      || fail "o Django não conseguiu ler o banco temporário."
  else
    log "Aviso: imagem web não encontrada; validação limitada à importação SQL."
  fi

  printf 'DROP DATABASE IF EXISTS `%s`;\n' "$TEMP_DB" | mysql_admin \
    || fail "não foi possível remover o banco temporário."
  TEMP_DB=""
  log "Validação concluída: o backup pode ser importado. O banco ativo não foi tocado."
  exit 0
fi

read -rsp "Confirme que deseja substituir o banco '$MYSQL_DATABASE' pelo backup selecionado (digite SIM): " confirm
echo
[[ "$confirm" == "SIM" ]] || { log "Operação cancelada."; exit 0; }

make_safety_snapshot

log "Parando web e proxy para restauração..."
docker compose stop web proxy >/dev/null 2>&1 || true
APP_STOPPED=1

if ! restore_database "$MYSQL_DATABASE" "$SQL_TMP"; then
  log "Falha na importação. Iniciando rollback..."
  rollback_from_safety || fail "a importação e o rollback falharam. Use o backup de segurança manualmente."
  fail "a importação falhou; o snapshot de segurança foi restaurado."
fi

if ! run_django check; then
  log "O Django não passou no check. Iniciando rollback..."
  rollback_from_safety || fail "o check falhou e o rollback também. Use o backup de segurança manualmente."
  fail "o check do Django falhou; o snapshot foi restaurado."
fi

if ! run_django migrate --noinput; then
  log "A migração falhou. Iniciando rollback..."
  rollback_from_safety || fail "a migração e o rollback falharam. Use o backup de segurança manualmente."
  fail "a migração falhou; o snapshot foi restaurado."
fi

log "Reiniciando web e proxy..."
docker compose start web proxy >/dev/null
APP_STOPPED=0

if ! wait_for_http; then
  log "A aplicação não respondeu HTTP 200. Iniciando rollback..."
  docker compose stop web proxy >/dev/null 2>&1 || true
  APP_STOPPED=1
  rollback_from_safety || fail "a aplicação não subiu e o rollback falhou. Use o backup de segurança manualmente."
  fail "a aplicação não respondeu após a restauração; o snapshot foi restaurado."
fi

log "Restauração concluída com sucesso: $(basename "$SELECTED_BACKUP")"
log "Confira os containers com: cd $APP_DIR && docker compose ps"
