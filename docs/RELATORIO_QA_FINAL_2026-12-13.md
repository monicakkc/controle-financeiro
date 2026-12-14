# Relatório final de QA e endurecimento — 2026-12-13

## 1. Objetivo

Consolidar a revisão de QA sênior da aplicação de controle financeiro após a migração do VirtualBox para VMware Workstation, registrar as correções aplicadas, as evidências de validação e o procedimento operacional de backup/restauração.

## 2. Ambiente validado

| Componente | Configuração |
|---|---|
| Hipervisor | VMware Workstation |
| SO da VM | Ubuntu Server (sem interface gráfica), `open-vm-tools` |
| Endereço | `192.168.1.250` (fixo) |
| Aplicação | Django 5.2.20 + gunicorn, whitenoise, mysqlclient |
| Banco | MySQL 8.4 (volume `mysql_data`) |
| Proxy/TLS | Caddy 2 (TLS local, HTTP/2) |
| Orquestração | Podman + provedor `docker-compose` |
| Diretório da aplicação | `/opt/finapp` |
| Shares | `/mnt/hgfs` (projeto) e `/mnt/finapp-backups` (backups) |

## 3. Resumo executivo

| Item | Situação |
|---|---|
| Aplicação no ar (`GET /entrar/`) | 200 |
| HSTS | `max-age=31536000; includeSubDomains; preload` |
| Rate limit no login | 429 após 5 tentativas em 5 minutos em `/entrar/` e `/admin/login/`, com contador compartilhado no MySQL |
| Paginação nas listagens | 50 itens por página em 3 telas |
| Testes automatizados | 42 testes aprovados na VM em 2026-12-14 (14 de regras + 16 operacionais + 12 de segurança) |
| Backup criptografado diário | cron diário (novo padrão; timer systemd desativado) |
| Restauração de backup validada | 35 tabelas, HTTP 200 em ambiente isolado |
| Sincronização Windows → VM | conferida por `md5sum` |

## 4. Alterações implementadas

### 4.1 Cabeçalhos de segurança (HSTS)

| Arquivo | Alteração |
|---|---|
| `finapp/settings.py` | `SECURE_HSTS_SECONDS`, `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD`, com valores vindos do `.env` |
| `.env.example` | `DJANGO_HSTS_SECONDS=31536000`, `DJANGO_HSTS_INCLUDE_SUBDOMAINS=true`, `DJANGO_HSTS_PRELOAD=true` |
| `setup-vm.sh` | grava e preserva essas variáveis no `.env` da VM |

Efeito: o navegador passa a exigir HTTPS para o host por um ano, impedindo downgrade acidental para HTTP.

### 4.2 Limitação de tentativas de login

| Arquivo | Alteração |
|---|---|
| `dashboard/middleware.py` | `LoginRateLimitMiddleware`: limita POSTs em `/entrar/` e `/admin/login/` por IP + usuário e por IP, responde `429` com `Retry-After`, zera o contador em login bem-sucedido e registra falhas/bloqueios |
| `finapp/settings.py` | middleware registrado em `MIDDLEWARE`; `DatabaseCache` compartilhado em produção (`finapp_cache`) e `LocMemCache` nos testes; `LOGIN_RATE_LIMIT_*`, `TRUSTED_PROXY_COUNT` e logger `finapp.security` |
| `compose.yaml` | executa `python manage.py createcachetable` antes das migrações |
| `Caddyfile` | sobrescreve `X-Forwarded-For` com o IP real da conexão |
| `.env.example` / `setup-vm.sh` | variáveis documentadas e propagadas |

### 4.3 Paginação das listagens

| Arquivo | Alteração |
|---|---|
| `dashboard/views.py` | `movement_list`, `card_transaction_list` e `debt_list` usam `Paginator(..., 50)` e enviam `page_obj` |
| `templates/dashboard/movements.html` | controles `← Anterior / Página X de Y / Próxima →` |
| `templates/dashboard/card_transactions.html` | idem, preservando `mes` e `ano` na URL |
| `templates/dashboard/debts.html` | idem |

### 4.4 Recuperação de desastre

| Arquivo | Função |
|---|---|
| `restore-db.sh` | restauração real: lista backups, pede confirmação, descriptografa com `age`, descomprime, para `web`/`proxy`, importa no MySQL e reinicia |
| `verify-restore.sh` | validação não destrutiva: importa o backup em MySQL temporário (`tmpfs`, rede interna), sobe a imagem atual da aplicação e exige HTTP 200 |

### 4.5 Isolamento da execução de testes

`finapp/settings.py` passou a detectar execução de testes com `TESTING = "test" in sys.argv` e, apenas nesse caso:

- `SECURE_SSL_REDIRECT = False` — o test client usa `http://testserver`; sem isso todo POST retornava 301 em vez de 302;
- `STORAGES["staticfiles"]` trocado por `StaticFilesStorage` — evita `Missing staticfiles manifest entry` em ambiente sem `collectstatic`.

Nenhum desses ajustes tem efeito em produção (gunicorn não roda com `test` no `argv`).

### 4.6 Fase 2 — admin, senha e login

| Arquivo | Alteração |
|---|---|
| `finapp/urls.py` | `/admin/` só é registrado com `ENABLE_ADMIN=true`; rotas `/senha/` e `/senha/alterada/` |
| `dashboard/admin.py` | `ReadOnlyModelAdmin` em todos os modelos do app; `admin.site.has_permission` restrito a superusuário |
| `templates/registration/password_change_*.html` | telas de troca de senha no mesmo layout do sistema |
| `templates/partials/sidebar.html` | link **Alterar senha** |
| `dashboard/tests/test_security_hardening.py` | testes do limitador, do admin e da troca de senha |

Com `ENABLE_ADMIN=false` (padrão), `/admin/` responde 404. Quando habilitado,
somente superusuário entra e nenhum modelo financeiro pode ser adicionado,
alterado ou excluído. O procedimento operacional está em
[`docs/SEGURANCA_ACESSO.md`](SEGURANCA_ACESSO.md).

## 5. Evidências de validação

### 5.1 Headers na ponta

```bash
curl -kI https://192.168.1.250/entrar/
```

```
HTTP/2 200
strict-transport-security: max-age=31536000; includeSubDomains; preload
x-frame-options: DENY
referrer-policy: same-origin
x-content-type-options: nosniff
```

### 5.2 Testes automatizados

```bash
cd /opt/finapp
PW=$(grep -m1 '^MYSQL_ROOT_PASSWORD=' .env | cut -d= -f2-)
docker compose run --rm --no-deps -e MYSQL_USER=root -e MYSQL_PASSWORD="$PW" \
  web python manage.py test dashboard --verbosity=1
```

```
Found 42 test(s).
System check identified no issues (0 silenced).
Ran 42 tests in 19.4s
OK
```

Cobrem: regras de saldo e resultado, orçamento mensal, cartão/parcelamento/fatura paga, cartão pré-pago, importação CSV (memória de categorias e duplicidade), escopo de acesso por usuário, exigência de POST para mudanças de estado, fluxo de dívidas e aportes, leitura de OFX, scripts operacionais de backup/restore, limitador de login, permissões do admin e troca de senha.

### 5.3 Backup e restauração validada

```bash
sudo bash /opt/finapp/verify-restore.sh
```

```
Validando backup finapp-mysql-20261213T153359Z.sql.gz.age em contêineres temporários isolados do banco ativo e da rede externa...
Restauração isolada validada: 35 tabelas importadas; Django iniciou, aplicou migrações e respondeu HTTP 200.
Os contêineres temporários serão removidos agora.
```

Estado do agendamento:

```
cron diário  02:00 America/Sao_Paulo (timer systemd desativado)
```

Backups existentes na share `finapp-backups`:

```
finapp-mysql-20261211T164309Z.sql.gz.age
finapp-mysql-20261211T164734Z.sql.gz.age
finapp-mysql-20261212T133606Z.sql.gz.age
finapp-mysql-20261213T153359Z.sql.gz.age
finapp-mysql-20261214T010427Z.sql.gz.age
finapp-recovery-key.txt.age
```

### 5.4 Fase 2 — admin, senha e limite compartilhado

```bash
curl -kI https://192.168.1.250/admin/ | head -n 1
curl -kI https://192.168.1.250/senha/ | grep -iE '^HTTP|^location'
curl -kI https://192.168.1.250/entrar/ | grep -iE '^HTTP|strict-transport'
```

```
HTTP/2 404
HTTP/2 302
location: /entrar/?next=/senha/
HTTP/2 200
strict-transport-security: max-age=31536000; includeSubDomains; preload
```

A tabela de cache existe no banco ativo:

```bash
docker compose exec -T db sh -ec \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot "$MYSQL_DATABASE" --batch --skip-column-names -e "SHOW TABLES LIKE \"finapp_cache\";"'
```

```
finapp_cache
```

Teste manual com os dois workers do gunicorn e o mesmo IP/usuário:

```
tentativa 1: 200
tentativa 2: 200
tentativa 3: 200
tentativa 4: 200
tentativa 5: 200
tentativa 6: 429
```

O logger `finapp.security` registrou `login falhou`, `login bloqueado` e `login aceito`, sem senha.

## 6. Incidentes resolvidos durante a implantação

| Sintoma | Causa raiz | Correção |
|---|---|---|
| HTTP/2 502 com `admin.E402`/`admin.E404` | `TEMPLATES["OPTIONS"]["context_processors"]` com erro de digitação (`context_processor`) | bloco `TEMPLATES` regravado |
| HTTP/2 502 com `Worker failed to boot` | `from django.http import HttpResponseTooManyRequests` — classe inexistente no Django | `HttpResponse(..., status=429)` + `Retry-After` |
| Sessão SSH encerrando ao colar comandos | `exit 1` executado no shell interativo | blocos passaram a rodar em subshell `( ... )` |
| `301 != 302` nos testes | `DJANGO_FORCE_HTTPS=true` no `.env` | `SECURE_SSL_REDIRECT = False` quando `TESTING` |
| `Missing staticfiles manifest entry` nos testes | `CompressedManifestStaticFilesStorage` sem `collectstatic` | `StaticFilesStorage` quando `TESTING` |
| Arquivos copiados da share chegando desatualizados | share publicada apontava para cópia antiga / atraso do Google Drive + hgfs | share republicada; conferência por `md5sum`; remontagem com `vmhgfs-fuse` |

## 7. Operação

### 7.1 Rotina diária (automática)

O backup roda por **cron** (`/etc/cron.d/finapp-backup`), todos os dias às 02:00 de America/Sao_Paulo, chamando `/usr/local/sbin/finapp-db-backup-scheduled`. O wrapper executa o backup no máximo uma vez por dia (controle em `/var/lib/finapp-backup/last-run`), grava o resultado em `/var/lib/finapp-backup/last-status` e permite alerta de falha por `FINAPP_BACKUP_ALERT_CMD`. O backup executa `backup-db.sh`: dump com `--single-transaction`, rotinas, triggers e eventos, compressão gzip, criptografia `age`, validação de integridade e publicação na share.

> **Aplicado em 2026-12-14:** `setup-backup.sh` instalou o cron diário e a limpeza, desativou o timer systemd antigo (`not-found`) e criou um backup novo. O `last-status` registrou `success`.

A retenção é garantida pelo cron diário `/etc/cron.d/finapp-backup-cleanup` (03:15 America/Sao_Paulo), que roda `/usr/local/sbin/finapp-backup-cleanup`, registra em `/var/log/finapp-backup-cleanup.log` o que removeu, preserva sempre os 3 backups mais recentes e aborta se a share não estiver montada. A chave de recuperação `finapp-recovery-key.txt.age` não é afetada. O `backup-db.sh` não apaga mais arquivos; a limpeza é responsabilidade exclusiva desse cron.

### 7.2 Rotina mensal (manual, recomendada)

```bash
cd /opt/finapp
sudo bash restore-db.sh --verify-only
sudo bash verify-restore.sh
```

O `--verify-only` testa o **mesmo caminho de importação do script de emergência** em um banco temporário, sem tocar no banco ativo. O `verify-restore.sh` complementa com containers isolados e inicialização completa do Django. Nenhum dos dois altera a base real.

### 7.3 Restauração real (somente em incidente)

```bash
sudo bash /opt/finapp/restore-db.sh
```

Substitui os dados atuais. Antes de executar, gere um backup do estado corrente e confirme a data do arquivo escolhido.

### 7.4 Guarda das chaves

- `/root/.config/finapp/backup-identity.txt` — chave privada `age` usada para descriptografar.
- `finapp-recovery-key.txt.age` — cópia de recuperação dessa chave, protegida pela passphrase definida na configuração.
- A passphrase fica no gerenciador de senhas do responsável.

Sem a chave **e** a passphrase não há recuperação possível. Guarde uma cópia da chave fora da VM.

## 8. Pendências e recomendações

| Item | Justificativa |
|---|---|
| Publicar a share de uma pasta fora do Google Drive (ex. `C:\finapp`) | evita atraso de cache do hgfs |
| Adicionar `django-csp` (Content Security Policy) | próxima camada de defesa do navegador |
| Índices compostos conforme volume real | avaliar com dados reais após alguns meses |
| Teste de restauração em VM de substituição | valida também o sistema operacional e os volumes, não só o dump |

## 9. Apêndice — comandos de diagnóstico

```bash
# estado dos containers
cd /opt/finapp && docker compose ps

# logs da aplicação
cd /opt/finapp && docker compose logs --tail=50 web

# configurações efetivas carregadas pelo Django
cd /opt/finapp && docker compose exec web python -c \
  "from django.conf import settings; print(settings.SECURE_HSTS_SECONDS, settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS)"

# headers de segurança na ponta
curl -kI https://192.168.1.250/entrar/ | grep -iE "^HTTP|strict-transport|x-frame|referrer"

# conferir sincronização com a share
md5sum /mnt/hgfs/finapp/settings.py /opt/finapp/finapp/settings.py

# remontar share do projeto (quando necessário)
sudo umount /mnt/hgfs 2>/dev/null
sudo vmhgfs-fuse .host:/finapp /mnt/hgfs -o allow_other

# remontar share de backup
sudo umount /mnt/finapp-backups 2>/dev/null
sudo vmhgfs-fuse .host:/backups /mnt/finapp-backups -o allow_other
```
