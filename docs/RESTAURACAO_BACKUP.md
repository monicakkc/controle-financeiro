# Verificação e restauração de backup

## O que está configurado

`setup-backup.sh` cria uma chave `age` privada na VM, protege uma cópia de recuperação dessa chave com a senha definida durante a configuração e grava backups MySQL compactados e criptografados na pasta compartilhada `finapp-backups`. No fim, ele instala o agendamento diário (`setup-backup-cron.sh`) e a limpeza (`setup-backup-cleanup.sh`). `backup-db.sh` valida a descriptografia e a integridade gzip antes de publicar cada arquivo.

O agendamento fica em `/etc/cron.d/finapp-backup`: o cron roda diariamente às 02:00 (America/Sao_Paulo) e chama `/usr/local/sbin/finapp-db-backup-scheduled`. Por padrão o backup é executado **uma vez por dia**; o intervalo pode ser alterado com `FINAPP_BACKUP_INTERVAL_DAYS` ao rodar o setup. O wrapper grava a data da última execução em `/var/lib/finapp-backup/last-run` e o resultado em `/var/lib/finapp-backup/last-status`.

O timer systemd antigo (`finapp-db-backup.timer`) é desativado e removido pelo setup para não gerar backup duplicado. Para conferir o estado real na VM:

```bash
systemctl is-enabled finapp-db-backup.timer 2>&1   # deve indicar disabled/not-found
systemctl status cron --no-pager
cat /var/lib/finapp-backup/last-status
tail -n 20 /var/log/finapp-backup.log
cat /etc/cron.d/finapp-backup
```

> **Pendente de aplicação:** as mudanças desta rodada estão no branch de melhorias. Na VM, rode `sudo bash /opt/finapp/setup-backup.sh` para instalar o cron diário e a limpeza, ou `sudo bash /opt/finapp/setup-backup-cron.sh` apenas para o agendamento.

A limpeza fica em `/etc/cron.d/finapp-backup-cleanup`, diária às 03:15, removendo backups com mais de 30 dias e preservando sempre os 3 mais recentes. A chave de recuperação `finapp-recovery-key.txt.age` não é removida.

### Alerta de falha

Opcionalmente, crie um executável (por exemplo `/usr/local/sbin/finapp-backup-alert`) que receba a mensagem de erro como argumento e registre o caminho em `/etc/cron.d/finapp-backup`:

```bash
sudo tee /usr/local/sbin/finapp-backup-alert >/dev/null <<'EOF'
#!/usr/bin/env bash
set -Eeuo pipefail
curl -fsS -m 10 --data-urlencode "text=$1" https://seu-endpoint-de-alerta >/dev/null
EOF
sudo chmod 750 /usr/local/sbin/finapp-backup-alert
# acrescente ao /etc/cron.d/finapp-backup:
# FINAPP_BACKUP_ALERT_CMD=/usr/local/sbin/finapp-backup-alert
```

O wrapper executa o comando via `bash -c` e passa a mensagem como argumento. Sem o hook, a falha fica registrada em `last-status` e no log `/var/log/finapp-backup.log`.

## Validação isolada (não destrutiva)

Há duas verificações complementares:

1. **`restore-db.sh --verify-only`** testa o **mesmo caminho de importação do script de emergência**, em um banco temporário no MySQL ativo. Ele concede ao usuário da aplicação privilégios apenas nesse banco temporário, valida a leitura pelo Django, não altera o banco real e remove o banco temporário ao final.
2. **`verify-restore.sh`** sobe um MySQL temporário isolado e a imagem atual do Django, validando também a inicialização completa da aplicação. Ele usa a chave de recuperação e containers temporários.

Na VM, como `root`:

```bash
cd /opt/finapp
bash restore-db.sh --verify-only
# ou, para um arquivo específico:
bash restore-db.sh --verify-only finapp-mysql-20261213T153359Z.sql.gz.age

# validação completa em ambiente isolado:
bash verify-restore.sh
```

O modo `--verify-only` exige a chave privada normal em `/root/.config/finapp/backup-identity.txt`. O `verify-restore.sh` usa a chave de recuperação `finapp-recovery-key.txt.age` e pede a senha correspondente.

### Validação executada em 2026-12-14

O caminho novo foi validado na VM com o backup `finapp-mysql-20261214T010427Z.sql.gz.age`:

- 35 tabelas importadas no banco temporário;
- Django leu 35 movimentações;
- banco temporário removido ao final;
- banco ativo não foi alterado.

O agendamento diário também foi aplicado: `last-status` com `success`, backup novo criado e `finapp-db-backup.timer` retornando `not-found`.

## Restauração real

Uma restauração substitui os dados atuais pelo conteúdo do backup e pode perder lançamentos feitos depois da data do arquivo. O `restore-db.sh` executa esta sequência:

1. valida root, montagem da share, `.env`, nome do banco, chave e comandos;
2. descriptografa e descomprime o backup **antes** de parar a aplicação;
3. confirma que o SQL não está vazio e contém `CREATE TABLE`;
4. gera um snapshot de segurança do banco atual e valida o gzip;
5. para `web` e `proxy`;
6. recria o banco com `utf8mb4`, seleciona o banco explicitamente e importa sem `--force`;
7. valida a contagem de tabelas, roda `manage.py check`, aplica migrações e exige HTTP 200;
8. se qualquer etapa falhar, restaura o snapshot de segurança e reinicia a aplicação;
9. um `trap` garante que `web` e `proxy` sejam reiniciados mesmo em erro.

```bash
sudo bash /opt/finapp/restore-db.sh
```

Antes de confirmar, confira a data do backup. A operação não é reversível sem outro backup; o snapshot automático é a primeira linha de defesa, mas não substitui uma cópia externa.

## Restauração produtiva completa

O teste isolado comprova que o dump pode ser importado e que a imagem atual lê a cópia; ele não substitui uma recuperação completa do sistema operacional e dos volumes em uma VM de substituição. Restaurar apenas o banco não recupera configurações do host, certificados do Caddy nem arquivos fora do MySQL.

Recomenda-se um ensaio trimestral de restauração e a conferência periódica de que a cópia chega à share/Drive. O objetivo operacional atual é **RPO de 24 horas** (backup diário) e **RTO a definir** após medir o tempo real de restauração.
