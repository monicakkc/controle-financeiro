#!/usr/bin/env bash
set -Eeuo pipefail
umask 022

# Instala a limpeza automática de backups antigos.
#
# Script instalado: /usr/local/sbin/finapp-backup-cleanup
# Cron:             /etc/cron.d/finapp-backup-cleanup (diário, 03:15 America/Sao_Paulo)
#
# Regra: remove backups finapp-mysql-*.sql.gz.age com mais de 30 dias,
# preservando sempre os 3 mais recentes, sem tocar na chave de recuperação
# (finapp-recovery-key.txt.age não corresponde ao padrão).

CLEANUP_CMD="/usr/local/sbin/finapp-backup-cleanup"
CRON_FILE="/etc/cron.d/finapp-backup-cleanup"
LOG_FILE="/var/log/finapp-backup-cleanup.log"
RETENTION_DAYS="${FINAPP_BACKUP_RETENTION_DAYS:-30}"
MIN_KEEP="${FINAPP_BACKUP_MIN_KEEP:-3}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Execute este script como root." >&2
  exit 1
fi

if ! systemctl is-active --quiet cron; then
  echo "Instalando e iniciando o serviço cron..."
  apt-get update
  apt-get install -y cron
  systemctl enable --now cron
fi

cat > "$CLEANUP_CMD" <<'CLEANUP_BODY'
#!/usr/bin/env bash
set -Eeuo pipefail

# Remove backups do banco mais antigos que RETENTION_DAYS,
# preservando sempre os MIN_KEEP mais recentes.
# Uso: finapp-backup-cleanup [--dry-run]

BACKUP_DIR="${FINAPP_BACKUP_DIR:-/mnt/finapp-backups}"
RETENTION_DAYS="${FINAPP_BACKUP_RETENTION_DAYS:-30}"
MIN_KEEP="${FINAPP_BACKUP_MIN_KEEP:-3}"
PATTERN="finapp-mysql-*.sql.gz.age"
DRY_RUN=0

if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
fi

if [[ ! -d "$BACKUP_DIR" ]]; then
  echo "$(date '+%F %T %Z') ERRO: $BACKUP_DIR nao existe" >&2
  exit 1
fi

if ! mountpoint -q "$BACKUP_DIR"; then
  echo "$(date '+%F %T %Z') ERRO: $BACKUP_DIR nao esta montado - limpeza abortada" >&2
  exit 1
fi

mapfile -t arquivos < <(find "$BACKUP_DIR" -maxdepth 1 -type f -name "$PATTERN" -printf '%T@ %p\n' 2>/dev/null | sort -rn | cut -d' ' -f2-)

total="${#arquivos[@]}"
if (( total == 0 )); then
  echo "$(date '+%F %T %Z') nenhum backup encontrado em $BACKUP_DIR"
  exit 0
fi

limite=$(( $(date +%s) - RETENTION_DAYS * 86400 ))
removidos=0

for i in "${!arquivos[@]}"; do
  if (( i < MIN_KEEP )); then
    continue
  fi
  arquivo="${arquivos[$i]}"
  mtime="$(stat -c %Y "$arquivo")"
  if (( mtime < limite )); then
    if (( DRY_RUN == 1 )); then
      echo "$(date '+%F %T %Z') [dry-run] removeria $(basename "$arquivo")"
    else
      rm -f -- "$arquivo"
      echo "$(date '+%F %T %Z') removido $(basename "$arquivo")"
    fi
    removidos=$(( removidos + 1 ))
  fi
done

if (( DRY_RUN == 0 )); then
  find "$BACKUP_DIR" -maxdepth 1 -type f -name '.finapp-mysql-*.partial' -mtime +1 -print -delete 2>/dev/null || true
fi

if (( DRY_RUN == 1 )); then
  modo="dry-run"
else
  modo="real"
fi

echo "$(date '+%F %T %Z') fim: total=$total removidos=$removidos preservados_minimos=$MIN_KEEP retencao_dias=$RETENTION_DAYS modo=$modo"
CLEANUP_BODY

chmod 750 "$CLEANUP_CMD"

if grep -qa CRON_TZ /usr/sbin/cron 2>/dev/null; then
  SCHEDULE="15 3 * * *"
  TIMEZONE_LINE="CRON_TZ=America/Sao_Paulo"
  DESCRICAO="03:15 America/Sao_Paulo"
else
  SCHEDULE="15 6 * * *"
  TIMEZONE_LINE="# host em UTC: 06:15 UTC = 03:15 America/Sao_Paulo"
  DESCRICAO="03:15 America/Sao_Paulo (06:15 UTC)"
fi

cat > "$CRON_FILE" <<CRON
# Limpeza diaria de backups com mais de $RETENTION_DAYS dias, $DESCRICAO
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
$TIMEZONE_LINE
$SCHEDULE root $CLEANUP_CMD >> $LOG_FILE 2>&1
CRON
chmod 644 "$CRON_FILE"

echo ""
echo "Tarefa criada em $CRON_FILE:"
cat "$CRON_FILE"

echo ""
echo "Simulação (dry-run, nada é apagado):"
"$CLEANUP_CMD" --dry-run

echo ""
echo "Backups presentes agora:"
ls -lh /mnt/finapp-backups/ | grep -E 'finapp-mysql|recovery-key' || true
