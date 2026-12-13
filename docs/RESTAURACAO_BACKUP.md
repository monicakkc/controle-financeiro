# Verificação e restauração de backup

## O que está configurado

`setup-backup.sh` cria uma chave `age` privada na VM, protege uma cópia de recuperação dessa chave com a senha definida durante a configuração e grava backups MySQL compactados e criptografados na pasta compartilhada `finapp-backups`. `backup-db.sh` valida a descriptografia e a integridade gzip antes de publicar cada arquivo. O agendamento é feito por cron: `/etc/cron.d/finapp-backup` dispara diariamente às 02:00 (America/Sao_Paulo) o wrapper `/usr/local/sbin/finapp-db-backup-3d`, que executa o backup quando passaram 72 horas desde o último. A limpeza fica em `/etc/cron.d/finapp-backup-cleanup`, diária às 03:15, removendo backups com mais de 30 dias e preservando sempre os 3 mais recentes.

O script `verify-restore.sh` valida a recuperação da chave, a descriptografia do backup e o gzip; importa o SQL em um MySQL temporário e inicia a imagem atual do Django apontada somente para essa cópia. Os dois contêineres usam uma rede interna sem acesso externo nem portas publicadas. Os dados do MySQL ficam em `tmpfs`, e os contêineres e a rede são removidos ao final. O banco ativo não é conectado nem alterado.

A validação completa foi executada na VM em 2026-12-13, com o backup `finapp-mysql-20261213T153359Z.sql.gz.age`: 35 tabelas importadas, migrações aplicadas e página de login respondendo HTTP 200. O resultado e as demais evidências estão em `docs/RELATORIO_QA_FINAL_2026-12-13.md`.

## Executar a validação isolada

Execute na VM Ubuntu como `root`, diretamente da pasta compartilhada:

```bash
bash /mnt/hgfs/verify-restore.sh
```

O script seleciona o backup mais recente por padrão e pede a senha da chave de recuperação. Para escolher um arquivo específico, passe somente o nome dele como argumento. O conteúdo SQL não é salvo em arquivo temporário e nenhuma imagem é baixada; as imagens `mysql:8.4` e da aplicação precisam já existir localmente na VM. A execução não exige reconstruir nem reiniciar a aplicação. No final, ele informa quantas tabelas foram importadas, quantas contas e movimentações estão acessíveis ao Django e o status HTTP da página de login; não mostra descrições nem valores financeiros.

## Restauração do banco em produção

Uma restauração substitui os dados atuais do banco pelo conteúdo do backup e pode perder lançamentos feitos depois da data do arquivo. O script `restore-db.sh` executa essa operação: lista os backups disponíveis, pede confirmação explícita, descriptografa e descomprime o arquivo, para `web` e `proxy`, importa o dump no MySQL ativo e reinicia a aplicação.

```bash
sudo bash /opt/finapp/restore-db.sh
```

Antes de confirmar, gere um backup do estado atual e confira a data do arquivo escolhido. A operação não é reversível sem outro backup.

## Restauração produtiva

O teste isolado comprova que o dump pode ser importado e que a imagem atual do aplicativo inicia e lê a cópia; ele não substitui uma recuperação completa do sistema operacional e dos volumes em uma VM de substituição. Restaurar apenas o banco não recupera configurações do host, certificados do Caddy nem arquivos fora do MySQL.
