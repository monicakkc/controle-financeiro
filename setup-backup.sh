#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="/opt/finapp"
BACKUP_DIR="/mnt/finapp-backups"
KEY_DIR="/root/.config/finapp"
KEY_FILE="$KEY_DIR/backup-identity.txt"
RECIPIENT_FILE="/etc/finapp-backup-recipient"
RECOVERY_FILE="$BACKUP_DIR/finapp-recovery-key.txt.age"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Execute este script como root." >&2
  exit 1
fi
if [[ ! -f "$APP_DIR/compose.yaml" ]]; then
  echo "Não encontrei a aplicação em $APP_DIR. Inicie-a antes de configurar o backup." >&2
  exit 1
fi
if ! mountpoint -q "$BACKUP_DIR"; then
  echo "A pasta $BACKUP_DIR não está montada. Confira a pasta compartilhada finapp-backups no VirtualBox." >&2
  exit 1
fi
if ! touch "$BACKUP_DIR/.finapp-write-check"; then
  echo "Não consigo gravar em $BACKUP_DIR." >&2
  exit 1
fi
rm -f "$BACKUP_DIR/.finapp-write-check"

if ! command -v age >/dev/null 2>&1; then
  apt-get update
  apt-get install -y age
fi

install -d -m 700 "$KEY_DIR"
if [[ ! -s "$KEY_FILE" ]]; then
  age-keygen -o "$KEY_FILE"
  chmod 600 "$KEY_FILE"
fi

if [[ ! -f "$RECOVERY_FILE" ]]; then
  echo "Defina uma senha forte e exclusiva para proteger a chave de recuperação. Guarde-a em um gerenciador de senhas; ela não será exibida nem enviada pelo chat."
  age --passphrase --armor --output "$RECOVERY_FILE" "$KEY_FILE"
  chmod 600 "$RECOVERY_FILE" 2>/dev/null || true
  echo "Chave de recuperação criptografada salva na pasta do Drive. A senha que você acabou de definir é necessária para restaurar backups."
fi

install -d -m 755 /etc
age-keygen -y "$KEY_FILE" > "$RECIPIENT_FILE"
chmod 644 "$RECIPIENT_FILE"
install -m 750 "$APP_DIR/backup-db.sh" /usr/local/sbin/finapp-db-backup

for helper in setup-backup-cron.sh setup-backup-cleanup.sh; do
  if [[ ! -f "$APP_DIR/$helper" ]]; then
    echo "Não encontrei $APP_DIR/$helper. Copie o pacote completo antes de configurar o backup." >&2
    exit 1
  fi
done

# Desativa o timer systemd antigo: o agendamento canônico é o cron diário
# instalado por setup-backup-cron.sh (um único mecanismo, sem backup duplicado).
if systemctl is-enabled --quiet finapp-db-backup.timer 2>/dev/null; then
  echo "Desativando finapp-db-backup.timer (o cron diário será o agendamento canônico)..."
  systemctl disable --now finapp-db-backup.timer 2>/dev/null || true
fi
rm -f /etc/systemd/system/finapp-db-backup.timer /etc/systemd/system/finapp-db-backup.service
systemctl daemon-reload 2>/dev/null || true

echo "Instalando o agendamento diário e a limpeza de backups antigos..."
bash "$APP_DIR/setup-backup-cron.sh"
bash "$APP_DIR/setup-backup-cleanup.sh"

echo "Backup automático diário configurado. Log: /var/log/finapp-backup.log"
echo "Último status: /var/lib/finapp-backup/last-status"
