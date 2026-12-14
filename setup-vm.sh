#!/usr/bin/env bash
set -euo pipefail

SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="/opt/finapp"
APP_BIND_IP="$(hostname -I | awk '{print $1}')"

if [[ -z "$APP_BIND_IP" ]]; then
  echo "Erro: não consegui descobrir o endereço IP da VM." >&2
  exit 1
fi

if [[ ! -f "$SOURCE_DIR/compose.yaml" || ! -f "$SOURCE_DIR/.env.example" || ! -f "$SOURCE_DIR/Caddyfile" ]]; then
  echo "Erro: faltam compose.yaml, .env.example ou Caddyfile em $SOURCE_DIR" >&2
  exit 1
fi

mkdir -p "$APP_DIR"
cp -a "$SOURCE_DIR/." "$APP_DIR/"
cd "$APP_DIR"

if [[ ! -f .env ]]; then
  cp .env.example .env
  python3 - <<'PY'
from pathlib import Path
import secrets

path = Path(".env")
values = {
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(64),
    "MYSQL_PASSWORD": secrets.token_urlsafe(32),
    "MYSQL_ROOT_PASSWORD": secrets.token_urlsafe(32),
}
lines = path.read_text().splitlines()
lines = [
    f"{line.split('=', 1)[0]}={values[line.split('=', 1)[0]]}"
    if line.split("=", 1)[0] in values else line
    for line in lines
]
path.write_text("\n".join(lines) + "\n")
PY
  chmod 600 .env
  echo "Arquivo .env local criado com senhas aleatórias. Os valores não serão exibidos."
else
  echo "Usando o .env local já existente; ele foi preservado."
fi

APP_BIND_IP="$APP_BIND_IP" python3 - <<'PY'
import os
from pathlib import Path

path = Path(".env")
address = os.environ["APP_BIND_IP"]
lines = path.read_text().splitlines()
updated = []
hosts_seen = False
bind_seen = False
csrf_seen = False

for line in lines:
    key, separator, value = line.partition("=")
    if not separator:
        updated.append(line)
        continue
    if key == "APP_BIND_IP":
        updated.append(f"APP_BIND_IP={address}")
        bind_seen = True
    elif key == "DJANGO_ALLOWED_HOSTS":
        hosts = [host.strip() for host in value.split(",") if host.strip()]
        if address not in hosts:
            hosts.append(address)
        updated.append(f"DJANGO_ALLOWED_HOSTS={','.join(hosts)}")
        hosts_seen = True
    elif key == "DJANGO_CSRF_TRUSTED_ORIGINS":
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        secure_origin = f"https://{address}"
        if secure_origin not in origins:
            origins.append(secure_origin)
        updated.append(f"DJANGO_CSRF_TRUSTED_ORIGINS={','.join(origins)}")
        csrf_seen = True
    elif key in {"DJANGO_FORCE_HTTPS", "DJANGO_SECURE_COOKIES"}:
        updated.append(f"{key}=true")
    elif key in {"DJANGO_HSTS_SECONDS", "DJANGO_HSTS_INCLUDE_SUBDOMAINS", "DJANGO_HSTS_PRELOAD"}:
        updated.append(line)
    else:
        updated.append(line)

if not hosts_seen:
    updated.append(f"DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,{address}")
if not bind_seen:
    updated.append(f"APP_BIND_IP={address}")
if not csrf_seen:
    updated.append(f"DJANGO_CSRF_TRUSTED_ORIGINS=https://{address}")

for key in ("DJANGO_FORCE_HTTPS", "DJANGO_SECURE_COOKIES", "DJANGO_HSTS_SECONDS", "DJANGO_HSTS_INCLUDE_SUBDOMAINS", "DJANGO_HSTS_PRELOAD", "LOGIN_RATE_LIMIT_ENABLED", "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", "LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS", "LOGIN_RATE_LIMIT_WINDOW_SECONDS", "TRUSTED_PROXY_COUNT", "ENABLE_ADMIN"):
    if not any(line.startswith(f"{key}=") for line in updated):
        if key == "DJANGO_HSTS_SECONDS":
            updated.append("DJANGO_HSTS_SECONDS=31536000")
        elif key == "LOGIN_RATE_LIMIT_MAX_ATTEMPTS":
            updated.append("LOGIN_RATE_LIMIT_MAX_ATTEMPTS=5")
        elif key == "LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS":
            updated.append("LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS=20")
        elif key == "LOGIN_RATE_LIMIT_WINDOW_SECONDS":
            updated.append("LOGIN_RATE_LIMIT_WINDOW_SECONDS=300")
        elif key == "TRUSTED_PROXY_COUNT":
            updated.append("TRUSTED_PROXY_COUNT=1")
        elif key == "ENABLE_ADMIN":
            updated.append("ENABLE_ADMIN=false")
        else:
            updated.append(f"{key}=true")

path.write_text("\n".join(updated) + "\n")
PY
chmod 600 .env
echo "Acesso HTTPS preparado em https://$APP_BIND_IP/entrar/"

echo "Iniciando o banco e o aplicativo em $APP_DIR..."
docker compose up --build -d
docker compose restart proxy
echo "Aguardando o proxy HTTPS preparar o certificado local..."
HTTPS_READY=0
for attempt in {1..20}; do
  if curl -kfsS "https://$APP_BIND_IP/entrar/" -o /dev/null 2>/dev/null; then
    HTTPS_READY=1
    break
  fi
  sleep 2
done

if [[ "$HTTPS_READY" -eq 1 ]] && docker compose exec -T proxy sh -c 'test -s /data/caddy/pki/authorities/local/root.crt' >/dev/null 2>&1; then
  docker compose exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > "$SOURCE_DIR/finapp-local-ca.crt"
  chmod 644 "$SOURCE_DIR/finapp-local-ca.crt"
  echo "Certificado raiz público exportado: $SOURCE_DIR/finapp-local-ca.crt"
else
  echo "O HTTPS ainda não respondeu. Confira os logs: cd $APP_DIR && docker compose logs --tail=100 proxy"
fi
echo
docker compose ps
