#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# Agenda o backup criptografado do banco usando cron.
#
# Por padrão o backup roda uma vez por dia (FINAPP_BACKUP_INTERVAL_DAYS=1).
# O wrapper guarda a data da última execução e evita duplicar o backup quando
# o cron roda mais de uma vez no mesmo dia.
#
# Este script desativa o timer systemd finapp-db-backup.timer para não gerar
# backup duplicado. O setup-backup.sh chama este script e o de limpeza ao final;
# rode-o isoladamente apenas para reconfigurar o agendamento.
#
# Alerta opcional de falha: defina FINAPP_BACKUP_ALERT_CMD com um comando que
# receba a mensagem como argumento, por exemplo:
#   export FINAPP_BACKUP_ALERT_CMD='curl -fsS -m 10 https://.../falha'
# O comando é executado via bash -c; use com cuidado e sem segredos no histórico.

BACKUP_CMD="/usr/local/sbin/finapp-db-backup"
WRAPPER="/usr/local/sbin/finapp-db-backup-scheduled"
OLD_WRAPPER="/usr/local/sbin/finapp-db-backup-3d"
CRON_FILE="/etc/cron.d/finapp-backup"
LOG_FILE="/var/log/finapp-backup.log"
INTERVAL_DAYS="${FINAPP_BACKUP_INTERVAL_DAYS:-1}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Execute este script como root." >&2
  exit 1
fi

if [[ ! -x "$BACKUP_CMD" ]]; then
  echo "Não encontrei $BACKUP_CMD. Rode setup-backup.sh primeiro." >&2
  exit 1
fi

if ! [[ "$INTERVAL_DAYS" =~ ^[1-9][0-9]*$ ]]; then
  echo "FINAPP_BACKUP_INTERVAL_DAYS deve ser um inteiro >= 1." >&2
  exit 1
fi

if ! systemctl is-active --quiet cron; then
  echo "Instalando e iniciando o serviço cron..."
  apt-get update
  apt-get install -y cron
  systemctl enable --now cron
fi

if systemctl is-enabled --quiet finapp-db-backup.timer 2>/dev/null; then
  echo "Desativando finapp-db-backup.timer (evita backup duplicado)..."
  systemctl disable --now finapp-db-backup.timer 2>/dev/null || true
fi
rm -f /etc/systemd/system/finapp-db-backup.timer /etc/systemd/system/finapp-db-backup.service
systemctl daemon-reload 2>/dev/null || true

install -d -m 700 /var/lib/finapp-backup

cat > "$WRAPPER" <<'WRAPPER_BODY'
#!/usr/bin/env bash
set -Eeuo pipefail

# Executa o backup apenas se o intervalo configurado já passou.
# Também registra o último resultado em /var/lib/finapp-backup/last-status.

BACKUP_CMD="/usr/local/sbin/finapp-db-backup"
STATE_DIR="/var/lib/finapp-backup"
STATE_FILE="$STATE_DIR/last-run"
STATUS_FILE="$STATE_DIR/last-status"
ALERT_CMD="${FINAPP_BACKUP_ALERT_CMD:-}"
INTERVAL_DAYS="${FINAPP_BACKUP_INTERVAL_DAYS:-1}"

install -d -m 700 "$STATE_DIR"

write_status() {
  printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S %Z')" "$1" > "$STATUS_FILE"
  chmod 600 "$STATUS_FILE"
}

notify_failure() {
  local message="$1"
  write_status "failed: $message"
  echo "$(date '+%Y-%m-%d %H:%M:%S %Z') ERRO: $message" >&2
  if [[ -n "$ALERT_CMD" ]]; then
    bash -c "$ALERT_CMD" _ "$message" || true
  fi
}

agora="$(date +%s)"

if [[ -f "$STATE_FILE" ]]; then
  ultimo="$(tr -dc '0-9' < "$STATE_FILE" || true)"
  if [[ -n "$ultimo" ]] && (( agora - ultimo < INTERVAL_DAYS * 86400 )); then
    echo "$(date '+%Y-%m-%d %H:%M:%S %Z') backup nao devido (ultimo: $(date -d "@$ultimo" '+%Y-%m-%d %H:%M:%S %Z'))"
    exit 0
  fi
fi

echo "$(date '+%Y-%m-%d %H:%M:%S %Z') iniciando backup"
"$BACKUP_CMD" || {
  status=$?
  notify_failure "backup falhou com codigo $status"
  exit "$status"
}

date +%s > "$STATE_FILE"
chmod 600 "$STATE_FILE"
write_status "success"
echo "$(date '+%Y-%m-%d %H:%M:%S %Z') backup concluido"
WRAPPER_BODY

chmod 750 "$WRAPPER"

# Remove o wrapper antigo de 72 h quando ele não estiver mais referenciado.
if [[ -f "$OLD_WRAPPER" ]] && ! grep -Rqs "$OLD_WRAPPER" /etc/cron.d /etc/systemd/system 2>/dev/null; then
  rm -f "$OLD_WRAPPER"
fi

if grep -qa CRON_TZ /usr/sbin/cron 2>/dev/null; then
  SCHEDULE="0 2 * * *"
  TIMEZONE_LINE="CRON_TZ=America/Sao_Paulo"
  DESCRICAO="02:00 America/Sao_Paulo"
else
  SCHEDULE="0 5 * * *"
  TIMEZONE_LINE="# host em UTC: 05:00 UTC = 02:00 America/Sao_Paulo"
  DESCRICAO="02:00 America/Sao_Paulo (05:00 UTC)"
fi

if (( INTERVAL_DAYS == 1 )); then
  INTERVAL_LABEL="diário"
else
  INTERVAL_LABEL="a cada $INTERVAL_DAYS dias"
fi

cat > "$CRON_FILE" <<CRON
# Backup criptografado do banco $INTERVAL_LABEL, $DESCRICAO
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
FINAPP_BACKUP_INTERVAL_DAYS=$INTERVAL_DAYS
$TIMEZONE_LINE
$SCHEDULE root $WRAPPER >> $LOG_FILE 2>&1
# Para alerta de falha, crie um comando executável e acrescente acima:
# FINAPP_BACKUP_ALERT_CMD=/usr/local/sbin/finapp-backup-alert
CRON
chmod 644 "$CRON_FILE"

echo ""
echo "Tarefa criada em $CRON_FILE:"
cat "$CRON_FILE"

echo ""
echo "Executando uma vez agora para validar e gravar o estado:"
# Migração do wrapper antigo (72 h) ou reconfiguração: força um backup novo,
# mesmo que o estado anterior diga que o intervalo ainda não venceu.
rm -f /var/lib/finapp-backup/last-run /var/lib/finapp-backup/last-status
"$WRAPPER"

echo ""
echo "Segunda execução (deve recusar, pois ainda não é devido):"
"$WRAPPER" || true

echo ""
echo "Estado atual:"
ULTIMO="$(cat /var/lib/finapp-backup/last-run)"
PROXIMO=$(( ULTIMO + INTERVAL_DAYS * 86400 ))
echo "  ultima execucao: $(date -d "@$ULTIMO" '+%Y-%m-%d %H:%M:%S %Z')"
echo "  proxima janela : $(date -d "@$PROXIMO" '+%Y-%m-%d %H:%M:%S %Z')"
echo "  ultimo status  : $(cat /var/lib/finapp-backup/last-status 2>/dev/null || echo 'desconhecido')"
echo "  log            : $LOG_FILE"
