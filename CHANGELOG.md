# Changelog

## [Não publicado] — 2026-12-14 (Fase 3)

### Adicionado

- Auditoria de faturas (`CardInvoiceAudit`), registrando fechamento e anulação com os dados antes e depois.
- Auditoria de pagamentos de fatura (`CardInvoicePaymentAudit`), registrando inclusão, alteração de conta/data e cancelamento.
- Tela de histórico da fatura em `/cartoes/faturas/<id>/historico/`, com os eventos da fatura e do pagamento.
- Link **Histórico** na lista de faturas, inclusive para faturas anuladas.
- Testes do fluxo completo de fechamento, pagamento, alteração, cancelamento e anulação em `dashboard/tests/test_card_invoice_audit.py`.

### Alterado

- O cancelamento do pagamento passou a rodar em transação com bloqueio da linha (`select_for_update`).
- O admin somente leitura também lista as duas novas tabelas de auditoria.

### Validação na VM (2026-12-14)

- Migração `0019_cardinvoice_audit` aplicada pelo start do container.
- Teste no navegador com cartão temporário: fechar fatura, pagar, alterar a data, cancelar o pagamento e anular a fatura.
- O histórico registrou `Fechada`, `Anulada`, `Registrado`, `Alterado` e `Cancelado`, com os dados antes/depois.
- Pagar uma fatura anulada retornou `404`; o saldo da conta voltou ao valor original após o cancelamento.
- Cartão de teste desativado e compra cancelada ao final.

## [Não publicado] — 2026-12-14 (Fase 2)

### Adicionado

- Tela de alteração de senha em `/senha/`, com link na barra lateral e encerramento das outras sessões ao trocar a senha.
- Limite de tentativas também em `/admin/login/`, com contador no cache compartilhado (tabela `finapp_cache`) e limite adicional por IP.
- Testes de integração do limitador, das permissões do admin e da troca de senha em `dashboard/tests/test_security_hardening.py`.
- Registro das tentativas de login (bloqueio, falha e sucesso) no logger `finapp.security`, sem senha.

### Alterado

- `/admin/` fica desativado por padrão (`ENABLE_ADMIN=false`) e responde 404; quando habilitado, exige superusuário e todos os modelos financeiros ficam somente leitura.
- O IP do cliente passa a ser lido da última entrada confiável de `X-Forwarded-For`; o Caddy sobrescreve o cabeçalho para impedir valores forjados.
- O comando do container web cria a tabela de cache antes das migrações (`manage.py createcachetable`).
- `.env.example` e `setup-vm.sh` documentam `ENABLE_ADMIN`, `TRUSTED_PROXY_COUNT` e `LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS`.

### Validação na VM (2026-12-14)

- `/admin/` respondeu `404`, `/senha/` redirecionou para o login e `/entrar/` respondeu `200` com HSTS.
- A tabela `finapp_cache` foi criada no banco `financas`.
- Suíte completa: 42 testes, todos aprovados.
- Teste manual com dois workers: 5 respostas `200` e a 6ª `429` no mesmo IP/usuário.
- Logs do logger `finapp.security` registraram falha, bloqueio e sucesso, sem senha.

## [Não publicado] — 2026-12-13

### Adicionado

- Roteiro de melhorias em `docs/ROTEIRO_MELHORIAS_2026-12-13.md`, com diagnóstico, prioridades e critérios de aceite.
- Modo `--verify-only` no `restore-db.sh`: importa o backup em banco temporário, valida com o Django e remove o banco ao final, sem tocar no banco ativo.
- Snapshot de segurança automático antes da restauração real e rollback em caso de falha.
- Registro de último status do backup (`/var/lib/finapp-backup/last-status`) e hook opcional `FINAPP_BACKUP_ALERT_CMD` para alerta de falha.
- Teste de restauração pelo mesmo caminho do script de emergência (`restore-db.sh --verify-only`).
- Dump do backup agora inclui rotinas, triggers e eventos (`--routines --triggers --events`).
- 16 testes dos scripts e da configuração operacional em `dashboard/tests/test_operational_scripts.py` (restore, backup, agendamento, cache e Caddy).

### Alterado

- `restore-db.sh` agora seleciona explicitamente o banco, remove `--force`, valida o SQL antes de parar a aplicação, reinicia os containers em caso de erro e verifica tabelas, `manage.py check`, migrações e HTTP 200.
- `--verify-only` concede ao usuário da aplicação privilégios apenas no banco temporário, permitindo validar a leitura pelo Django sem alterar o banco ativo.
- Backup padrão passa a ser diário (`FINAPP_BACKUP_INTERVAL_DAYS=1`), mantendo o intervalo configurável.
- O cron diário passa a ser o único agendamento; `setup-backup.sh` desativa e remove o timer systemd antigo e instala cron + limpeza.
- A retenção de 30 dias (preservando 3 backups) fica centralizada no `finapp-backup-cleanup`; o `backup-db.sh` não apaga mais arquivos.
- Documentação de backup/restauração e relatório de QA atualizados para o novo fluxo.

### Removido

- Cópias antigas de conflito do Google Drive em `dashboard/card_services (# Edit conflict ...).py` e `static/css/app (# Edit conflict ...).css`. Os arquivos foram preservados fora do repositório antes da remoção.
- Cópias antigas e não referenciadas em `dashboard/setup-vm.sh` e `dashboard/.env.example` (versões sem HSTS/rate limit), preservadas em `%TEMP%\finapp-artefatos-20261213` antes da remoção.

### Validação na VM (2026-12-14)

- `restore-db.sh --verify-only` validado com o backup `finapp-mysql-20261214T010427Z.sql.gz.age`: 35 tabelas, 35 movimentações lidas pelo Django e banco ativo intacto.
- Cron diário instalado, timer systemd antigo removido (`not-found`) e `last-status` com `success`.
- Aplicação respondendo `HTTP/2 200` com HSTS após a atualização.

### Observações

- Suíte completa executada na VM em 2026-12-14: 27 testes, todos aprovados.
- A tag `v1.0-homologada-2026-12-13` registra o estado anterior às mudanças.
