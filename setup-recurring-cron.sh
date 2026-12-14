#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

# Agenda a geracao mensal das movimentacoes previstas das recorrencias.
#
# Escreve /usr/local/sbin/finapp-recurring-generate (wrapper) e
# /etc/cron.d/finapp-recurring (dia 1o de cada mes, 06:00).
# O comando padrao gera as previsoes do mes seguinte e e idempotente:
# rodar duas vezes nao duplica competencias ja geradas.
#
# A instalacao apenas valida com --dry-run; nenhuma previsao real e
# criada por este script. Para a primeira geracao real, rode o wrapper
# manualmente (ver saida ao final).

WRAPPER="/usr/local/sbin/finapp-recurring-generate"
CRON_FILE="/etc/cron.d/finapp-recurring"
LOG_FILE="/var/log/finapp-recurring.log"
APP_DIR="${FINAPP_APP_DIR:-/opt/finapp}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Execute este script como root." >&2
  exit 1
fi

if [[ ! -f "$APP_DIR/compose.yaml" && ! -f "$APP_DIR/docker-compose.yml" && ! -f "$APP_DIR/docker-compose.yaml" ]]; then
  echo "Nao encontrei o projeto em $APP_DIR (compose.yaml ausente)." >&2
  echo "Defina FINAPP_APP_DIR=/caminho/do/projeto e tente novamente." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose nao responde em $APP_DIR. Verifique o servico web antes de agendar." >&2
  exit 1
fi

if ! systemctl is-active --quiet cron; then
  echo "Instalando e iniciando o servico cron..."
  apt-get update
  apt-get install -y cron
  systemctl enable --now cron
fi

cat > "$WRAPPER" <<WRAPPER_BODY
#!/usr/bin/env bash
set -Eeuo pipefail

# Gera as previsoes mensais das recorrencias (mes seguinte, padrao do comando).
# Argumentos sao repassados ao comando (ex.: --dry-run, --month 2027-01).

APP_DIR="${FINAPP_APP_DIR:-$APP_DIR}"
cd "\$APP_DIR"

echo "\$(date '+%Y-%m-%d %H:%M:%S %Z') gerando previsoes de recorrencias"
docker compose exec -T web python manage.py generate_recurring_movements "\$@"
echo "\$(date '+%Y-%m-%d %H:%M:%S %Z') geracao concluida"
WRAPPER_BODY
chmod 750 "$WRAPPER"

if grep -qa CRON_TZ /usr/sbin/cron 2>/dev/null; then
  SCHEDULE="0 6 1 * *"
  TIMEZONE_LINE="CRON_TZ=America/Sao_Paulo"
  DESCRICAO="06:00 do dia 1o, America/Sao_Paulo"
else
  SCHEDULE="0 9 1 * *"
  TIMEZONE_LINE="# host em UTC: 09:00 UTC = 06:00 America/Sao_Paulo"
  DESCRICAO="06:00 do dia 1o, America/Sao_Paulo (09:00 UTC)"
fi

cat > "$CRON_FILE" <<CRON
# Previsoes mensais das recorrencias, $DESCRICAO
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
FINAPP_APP_DIR=$APP_DIR
$TIMEZONE_LINE
$SCHEDULE root $WRAPPER >> $LOG_FILE 2>&1
CRON
chmod 644 "$CRON_FILE"
touch "$LOG_FILE"
chmod 600 "$LOG_FILE"

echo ""
echo "Tarefa criada em $CRON_FILE:"
cat "$CRON_FILE"

echo ""
echo "Validando com --dry-run (nada e gravado):"
"$WRAPPER" --dry-run

echo ""
echo "Instalacao concluida. Proximos passos:"
echo "  - Primeira geracao real (manual): $WRAPPER"
echo "  - Acompanhar o agendamento: tail -f $LOG_FILE"
echo "  - Ver agendamento: cat $CRON_FILE"
