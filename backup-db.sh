#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="/opt/finapp"
BACKUP_DIR="/mnt/finapp-backups"
RECIPIENT_FILE="/etc/finapp-backup-recipient"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
NAME="finapp-mysql-${STAMP}.sql.gz.age"
LOCAL_TMP="$(mktemp /var/tmp/finapp-backup.XXXXXX)"
PARTIAL="$BACKUP_DIR/.${NAME}.partial"

cleanup() {
  rm -f "$LOCAL_TMP" "$PARTIAL"
}
trap cleanup EXIT

if ! mountpoint -q "$BACKUP_DIR"; then
  echo "Erro: $BACKUP_DIR não está montado. Verifique a pasta compartilhada finapp-backups." >&2
  exit 1
fi
if [[ ! -r "$RECIPIENT_FILE" ]]; then
  echo "Erro: chave pública de backup não configurada em $RECIPIENT_FILE" >&2
  exit 1
fi

RECIPIENT="$(cat "$RECIPIENT_FILE")"
cd "$APP_DIR"

docker compose exec -T db sh -ec \
  'export MYSQL_PWD="$MYSQL_PASSWORD"; exec mysqldump --single-transaction --quick --skip-lock-tables --no-tablespaces --routines --triggers --events --default-character-set=utf8mb4 --user="$MYSQL_USER" "$MYSQL_DATABASE"' \
  | gzip -c \
  | age --encrypt --recipient "$RECIPIENT" > "$LOCAL_TMP"

if [[ ! -s "$LOCAL_TMP" ]]; then
  echo "Erro: o arquivo de backup ficou vazio." >&2
  exit 1
fi
age --decrypt --identity /root/.config/finapp/backup-identity.txt "$LOCAL_TMP" | gzip -t

cp "$LOCAL_TMP" "$PARTIAL"
mv "$PARTIAL" "$BACKUP_DIR/$NAME"
# A retenção (30 dias, preservando os 3 mais recentes) é responsabilidade do
# finapp-backup-cleanup, instalado por setup-backup-cleanup.sh.
echo "Backup criptografado criado: $BACKUP_DIR/$NAME"
