# Changelog

## [Não publicado] — 2026-12-13

### Adicionado

- Roteiro de melhorias em `docs/ROTEIRO_MELHORIAS_2026-12-13.md`, com diagnóstico, prioridades e critérios de aceite.
- Modo `--verify-only` no `restore-db.sh`: importa o backup em banco temporário, valida com o Django e remove o banco ao final, sem tocar no banco ativo.
- Snapshot de segurança automático antes da restauração real e rollback em caso de falha.
- Registro de último status do backup (`/var/lib/finapp-backup/last-status`) e hook opcional `FINAPP_BACKUP_ALERT_CMD` para alerta de falha.
- Teste de restauração pelo mesmo caminho do script de emergência (`restore-db.sh --verify-only`).
- Dump do backup agora inclui rotinas, triggers e eventos (`--routines --triggers --events`).
- 13 testes de regressão dos scripts operacionais em `dashboard/tests/test_operational_scripts.py` (restore, backup e agendamento).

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
