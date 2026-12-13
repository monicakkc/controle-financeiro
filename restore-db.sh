#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="/opt/finapp"
BACKUP_DIR="/mnt/finapp-backups"
KEY_DIR="/root/.config/finapp"
KEY_FILE="$KEY_DIR/backup-identity.txt"
RECIPIENT_FILE="/etc/finapp-backup-recipient"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Execute este script como root." >&2
  exit 1
fi
if [[ ! -f "$APP_DIR/compose.yaml" ]]; then
  echo "Não encontrei a aplicação em $APP_DIR." >&2
  exit 1
fi
if ! mountpoint -q "$BACKUP_DIR"; then
  echo "A pasta $BACKUP_DIR não está montada. Confira a pasta compartilhada de backup no VMware." >&2
  exit 1
fi

# Listar backups disponíveis
echo "Backups disponíveis em $BACKUP_DIR:"
mapfile -t backups < <(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'finapp-mysql-*.sql.gz.age' | sort -r)
if [[ ${#backups[@]} -eq 0 ]]; then
  echo "Nenhum backup encontrado." >&2
  exit 1
fi
for i in "${!backups[@]}"; do
  echo "  [$i] $(basename "${backups[$i]}")"
done

read -rp "Digite o número do backup para restaurar: " choice
if [[ ! "$choice" =~ ^[0-9]+$ ]] || [[ "$choice" -lt 0 ]] || [[ "$choice" -ge ${#backups[@]} ]]; then
  echo "Escolha inválida." >&2
  exit 1
fi

SELECTED_BACKUP="${backups[$choice]}"
echo "Selecionado: $(basename "$SELECTED_BACKUP")"

if [[ ! -r "$KEY_FILE" ]]; then
  echo "Chave privada de backup não encontrada em $KEY_FILE" >&2
  exit 1
fi

read -rsp "Confirme que deseja prosseguir (digite SIM): " confirm
echo
if [[ "$confirm" != "SIM" ]]; then
  echo "Operação cancelada."
  exit 0
fi

LOCAL_TMP="$(mktemp /var/tmp/finapp-restore.XXXXXX)"
SQL_TMP="$(mktemp /var/tmp/finapp-restore.XXXXXX.sql)"
cleanup() {
  rm -f "$LOCAL_TMP" "$SQL_TMP"
}
trap cleanup EXIT

echo "Descriptografando o backup..."
age --decrypt --identity "$KEY_FILE" < "$SELECTED_BACKUP" > "$LOCAL_TMP"

echo "Descomprimindo..."
gzip -d -c "$LOCAL_TMP" > "$SQL_TMP"

if [[ ! -s "$SQL_TMP" ]]; then
  echo "O backup restaurado está vazio. Abortando." >&2
  exit 1
fi

echo "Parando a aplicação para restauração consistente..."
cd "$APP_DIR"
docker compose stop web proxy 2>/dev/null || true

echo "Restaurando o banco de dados MySQL..."
docker compose exec -T db sh -ec \
  'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --user=root --force' \
  < "$SQL_TMP"

echo "Reiniciando a aplicação..."
docker compose start web proxy

echo "Restauração concluída com sucesso: $(basename "$SELECTED_BACKUP")"
echo "Verifique os containers com: cd $APP_DIR && docker compose ps"
