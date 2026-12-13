#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# Agenda o backup criptografado do banco a cada 3 dias usando cron.
#
# O agendamento diário do cron chama /usr/local/sbin/finapp-db-backup-3d,
# que só executa o backup quando já passaram 72 horas desde a última execução
# (controle por /var/lib/finapp-backup/last-run). Isso evita a distorção do
# "*/3" do cron, que na virada do mês produz intervalos de 1 a 4 dias.
#
# Este script desativa o timer systemd finapp-db-backup.timer para não gerar
# backup duplicado. Se você rodar setup-backup.sh novamente, rode este depois.

APP_DIR="/opt/finapp"
BACKUP_CMD="/usr/local/sbin/finapp-db-backup"
WRAPPER="/usr/local/sbin/finapp-db-backup-3d"
CRON_FILE="/etc/cron.d/finapp-backup"
LOG_FILE="/var/log/finapp-backup.log"
INTERVAL_DAYS="${FINAPP_BACKUP_INTERVAL_DAYS:-3}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Execute este script como root." >&2
  exit 1
fi

if [[ ! -x "$BACKUP_CMD" ]]; then
  echo "Não encontrei $BACKUP_CMD. Rode setup-backup.sh primeiro." >&2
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
  systemctl disable --now finapp-db-backup.timer
fi

install -d -m 700 /var/lib/finapp-backup

cat > "$WRAPPER" <<'WRAPPER_BODY'
#!/usr/bin/env bash
set -Eeuo pipefail

# Executa o backup somente se já passaram 72 h desde a última execução.
# Intervalo configurável por FINAPP_BACKUP_INTERVAL_DAYS.

BACKUP_CMD="/usr/local/sbin/finapp-db-backup"
STATE_DIR="/var/lib/finapp-backup"
STATE_FILE="$STATE_DIR/last-run"
INTERVAL_DAYS="${FINAPP_BACKUP_INTERVAL_DAYS:-3}"

install -d -m 700 "$STATE_DIR"

agora="$(date +%s)"

if [[ -f "$STATE_FILE" ]]; then
  ultimo="$(tr -dc '0-9' < "$STATE_FILE" || true)"
  if [[ -n "$ultimo" ]] && (( agora - ultimo < INTERVAL_DAYS * 86400 )); then
    echo "$(date '+%Y-%m-%d %H:%M:%S %Z') backup nao devido (ultimo: $(date -d "@$ultimo" '+%Y-%m-%d %H:%M:%S %Z'))"
    exit 0
  fi
fi

echo "$(date '+%Y-%m-%d %H:%M:%S %Z') iniciando backup"
"$BACKUP_CMD"
date +%s > "$STATE_FILE"
chmod 600 "$STATE_FILE"
echo "$(date '+%Y-%m-%d %H:%M:%S %Z') backup concluido"
WRAPPER_BODY

chmod 750 "$WRAPPER"

if grep -qa CRON_TZ /usr/sbin/cron 2>/dev/null; then
  SCHEDULE="0 2 * * *"
  TIMEZONE_LINE="CRON_TZ=America/Sao_Paulo"
  DESCRICAO="02:00 America/Sao_Paulo"
else
  SCHEDULE="0 5 * * *"
  TIMEZONE_LINE="# host em UTC: 05:00 UTC = 02:00 America/Sao_Paulo"
  DESCRICAO="02:00 America/Sao_Paulo (05:00 UTC)"
fi

cat > "$CRON_FILE" <<CRON
# Backup criptografado do banco a cada $INTERVAL_DAYS dias, $DESCRICAO
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
$TIMEZONE_LINE
$SCHEDULE root $WRAPPER >> $LOG_FILE 2>&1
CRON
chmod 644 "$CRON_FILE"

echo ""
echo "Tarefa criada em $CRON_FILE:"
cat "$CRON_FILE"

echo ""
echo "Executando uma vez agora para validar e gravar o estado:"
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
echo "  log            : $LOG_FILE"
