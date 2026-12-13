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

cat > /etc/systemd/system/finapp-db-backup.service <<'UNIT'
[Unit]
Description=Encrypted personal finance database backup
After=podman.socket

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/finapp-db-backup
UNIT

cat > /etc/systemd/system/finapp-db-backup.timer <<'UNIT'
[Unit]
Description=Daily encrypted personal finance database backup

[Timer]
OnCalendar=*-*-* 02:00:00 America/Sao_Paulo
Persistent=true
Unit=finapp-db-backup.service

[Install]
WantedBy=timers.target
UNIT

systemctl daemon-reload
echo "Criando o primeiro backup para verificar a configuração..."
/usr/local/sbin/finapp-db-backup
systemctl enable --now finapp-db-backup.timer
echo "Backup automático diário habilitado para 02:00 (America/Sao_Paulo)."
systemctl status finapp-db-backup.timer --no-pager
