# Roteiro de melhorias — 2026-12-13

## 1. Resumo executivo

O sistema já tem uma base funcional acima da média: modelo financeiro explícito, valores em `Decimal`, transações em operações críticas, auditoria em movimentações/cartões/dívidas/objetivos, importação com prévia, backup criptografado e testes de regras centrais.

O maior risco atual **não é falta de funcionalidade**: é a **recuperação de desastre**. O `restore-db.sh` importa o dump sem selecionar o banco e usa `--force`, o que pode terminar com código 0 sem restaurar os dados e deixar a aplicação parada. Esse é o primeiro item a corrigir.

> **Status em 2026-12-14:** Fases 0, 1, 2 e 3 implementadas e validadas na VM; Fases 4 e 5 implementadas e validadas na VM (suíte com 60 testes e conferência no navegador), pendentes de commit local. O `restore-db.sh` foi reescrito, o backup passou a ser diário por cron, o timer systemd foi desativado, o admin ficou desativado por padrão, o login ganhou limite compartilhado entre workers e as faturas passaram a ter auditoria. Nada foi enviado ao GitHub.
>
> **Evidências da Fase 1:** tag `v1.0-homologada-2026-12-13`; `bash -n` aprovado nos seis scripts; `restore-db.sh --verify-only` validado com o backup `finapp-mysql-20261214T010427Z.sql.gz.age` (35 tabelas, 35 movimentações lidas, banco ativo intacto); 27 testes aprovados na VM; `last-status` com `success`; timer `not-found`; aplicação `HTTP/2 200` com HSTS.
>
> **Evidências da Fase 2:** `/admin/` retorna 404 com `ENABLE_ADMIN=false`; admin somente leitura e restrito a superusuário quando habilitado; limitador cobre `/entrar/` e `/admin/login/` com contador no MySQL; tela `/senha/` disponível; 42 testes aprovados na VM; teste manual com dois workers bloqueou a 6ª tentativa (`200` nas 5 primeiras e `429` na 6ª). Detalhes em `docs/SEGURANCA_ACESSO.md`.
>
> **Evidências da Fase 3:** migração `0019_cardinvoice_audit` aplicada na VM; teste de ponta a ponta no navegador com cartão temporário registrou os cinco eventos (fatura **Fechada** e **Anulada**; pagamento **Registrado**, **Alterado** de 11/12 para 12/12 e **Cancelado**), cada um com `before`/`after`; a lista exibiu o link **Histórico** também na fatura anulada; pagar fatura anulada retornou `404`; saldo da conta voltou ao valor original após o cancelamento do pagamento; dados temporários limpos (compra cancelada e cartão desativado).
>
> **Implementação local das Fases 4 e 5 (2026-12-14):** busca e filtros de movimentações (`q`, `tipo`, `conta`, `categoria`, `situacao`, `origem`, `de`/`ate`) em `dashboard/movement_filters.py`, com totais do filtro, paginação preservando os parâmetros e testes em `dashboard/tests/test_movement_filters.py`; filtro `brl` (e `date_br`) em `dashboard/templatetags/formatting.py` aplicado a todos os valores monetários dos templates, folha `static/css/accessibility.css` com escala mínima de 12 px, conteúdo em 14 px, contrastes AA, foco visível e proteção contra rolagem horizontal, link “Pular para o conteúdo”, `aria-current` no menu, `scope="col"` e `<caption class="sr-only">` nas tabelas, resumo de erros `partials/form_errors.html` nos formulários e renomeação para **Lançar por texto**. Validação local: 45/45 templates compilados pelo motor do Django.
>
> **Evidências das Fases 4 e 5 na VM (2026-12-14):** suíte completa com **60 testes OK** (após corrigir 4 asserções dos testes novos); no navegador, home exibiu “Lançar por texto” e valores como `R$ 11.408,26`; a lista de movimentações abriu com o filtro `tipo=expense` aplicado, totais do filtro, `caption`/`scope` e `aria-current`, sem erros de console; o histórico da fatura do teste da Fase 3 mostrou `R$ 1,00` e datas `dd/mm/aaaa`; menor fonte computada de **12 px** nas páginas verificadas, sem rolagem horizontal na viewport de 650 px; **Lighthouse: acessibilidade 100 e boas práticas 100**. A matriz exata de larguras (360–1.280 px) não pôde ser emulada pela ferramenta de navegador disponível (`X-Frame-Options: DENY` impede iframe same-origin e não há emulação de dispositivo), ficando a conferência visual em dispositivo real como pendência menor.

Depois dele, a ordem recomendada é:

1. **Blindar** recuperação, admin e limitação de login.
2. **Usar melhor** o que já existe: busca/filtros, legibilidade, moeda e mobile.
3. **Fechar lacunas de confiança**: auditoria de faturas, contas a pagar, conciliação.
4. **Evoluir** com gráficos, recorrências e importação.
5. **Sustentar** com refatoração, performance, CI e CSP.

## 2. Como este roteiro foi montado

Fontes consultadas:

- `PRD_Organizacao_Financeira_Pessoal_MVP.md` e `PLANO_DE_IMPLEMENTACAO.md`;
- `app/docs/QA_RODADA_GERAL_2026-12-12.md`, `app/docs/RELATORIO_QA_FINAL_2026-12-13.md`;
- `app/docs/REGRAS_*.md`, `MAPEAMENTO_PLANILHA.md`, `LANCAMENTO_POR_TEXTO.md`, `RESTAURACAO_BACKUP.md`;
- código atual (`models.py`, `views.py`, `services.py`, `middleware.py`, `admin.py`, scripts de backup/restore, templates e CSS);
- revisão externa trazida pelo usuário (Claude).

Critérios de prioridade:

- **P0:** pode causar perda de dados, indisponibilidade ou acesso indevido.
- **P1:** afeta uso diário, confiança nos números ou legibilidade.
- **P2:** evolução importante, mas não bloqueante.
- **P3:** backlog de produto.

## 3. Veredito da revisão externa

### 3.1 O que foi confirmado no código

| Alegação | Situação | Evidência |
|---|---|---|
| `restore-db.sh` não seleciona o banco | **Confirmado, P0** | Linha 79 executa `mysql --user=root --force` sem o nome do banco. O dump do `mysqldump` não contém `USE`. |
| `--force` mascara falhas | **Confirmado, P0** | Com `--force`, erros de “No database selected” não interrompem o comando; o script pode anunciar sucesso. |
| Admin sem limite de tentativas | **Confirmado, P0/P1** | O middleware só atua em `request.path == "/entrar/"`; `/admin/login/` não é coberto. |
| Admin contorna regras de negócio | **Confirmado, P0/P1** | `FinancialMovementAdmin`, `FinancialAccountAdmin`, `CategoryAdmin`, `CardInvoiceAdmin`, `CardInvoicePaymentAdmin` e outros permitem edição/exclusão. Excluir uma movimentação apaga também a auditoria (`CASCADE`). |
| Limite de login por processo | **Confirmado** | Não há `CACHES` configurado; o padrão é `LocMemCache`, um contador por worker. Com 2 workers, o limite efetivo pode dobrar. |
| Pagamento de fatura sem histórico | **Confirmado** | `CardInvoicePayment` só tem `is_cancelled` e `updated_at`; editar sobrescreve, cancelar apenas marca. Não há modelo de auditoria nem tela de histórico. |
| `views.py` com 2.317 linhas | **Confirmado** | O arquivo tem exatamente 2.317 linhas. |
| Sobras de conflito do Google Drive | **Confirmado** | Existem `dashboard/card_services (# Edit conflict 2026-12-11 ...).py` e `static/css/app (# Edit conflict 2026-12-12 ...).css`, ambos ignorados pelo Git e não referenciados. |
| Letras de 8 a 11 px | **Confirmado** | Contagem no CSS: 8 px (5), 9 px (22), 10 px (38), 11 px (28). O corpo é 14 px, mas há muito texto auxiliar minúsculo. |
| Contraste abaixo do recomendado | **Confirmado em exemplos** | `#aaa2a3` sobre branco fica em ~2,5:1; `#827b80` fica em ~3,9:1. O mínimo AA para texto normal é 4,5:1. |
| Valores sem separador de milhar | **Confirmado** | `floatformat:2` produz `3500,00`; `floatformat:"2g"` produz `3.500,00`. Há 50 usos de `floatformat` nos templates. |
| Movimentações sem busca/filtro | **Confirmado** | A lista só pagina 50 itens; não filtra por mês, conta, categoria, tipo, situação ou texto. |
| “Lançar por IA” é baseado em regras | **Confirmado** | A interpretação é determinística e local, conforme `LANCAMENTO_POR_TEXTO.md`; não há modelo de IA. O nome atual superestima o recurso. |

### 3.2 O que está desatualizado ou não se aplica ao workspace atual

| Alegação | Situação real |
|---|---|
| “Não há Git no pacote” | **Não se aplica ao workspace atual.** Existe repositório em `app/`, branch `main` e remote `https://github.com/monicakkc/controle-financeiro.git`. O pacote enviado ao Claude provavelmente excluiu `.git`. Ainda assim, vale confirmar que o repositório é privado e proteger a branch. |
| “Há dois `setup-vm.sh`” | **Não encontrei duas cópias no workspace atual.** Existe apenas `app/setup-vm.sh`. Pode ter sido uma cópia antiga incluída no pacote. Antes de excluir qualquer arquivo, comparar as versões. |
| “Só existem 3 testes” | **Desatualizado.** A suíte tem 14 testes de regras (11 financeiros e 3 de OFX) e, no branch de melhorias, mais 13 testes estáticos dos scripts operacionais. Total validado na VM: 27 testes. Ainda faltam testes de integração para admin, faturas, exportação e filtros. |
| “O script não tem `set -e`” | **Impreciso.** `restore-db.sh` já usa `set -Eeuo pipefail`. O problema é o `--force` e a ausência do banco no comando `mysql`, que anulam a proteção. |
| “O `verify-restore.sh` já faz certo” | **Parcialmente.** Ele importa no banco correto, valida tabelas e sobe a aplicação, mas usa a chave de recuperação e um banco temporário; **não testa o caminho real do `restore-db.sh`**. |

### 3.3 O que a revisão externa não viu

1. **O restore pode deixar a aplicação fora do ar.** O script para `web` e `proxy`, mas o `trap` só limpa arquivos temporários; se a importação falhar, os containers não são reiniciados.
2. **O backup não era diário de fato.** O cron rodava todo dia, mas o wrapper `finapp-db-backup-3d` só executava se passaram 72 horas. Na prática, o RPO podia chegar a 3 dias — e a documentação chamava isso de “diário”. **Corrigido no branch:** o padrão passou a ser diário (`FINAPP_BACKUP_INTERVAL_DAYS=1`).
3. **Há duas descrições de agendamento.** O relatório fala em `finapp-db-backup.timer` (systemd) e a seção de operação fala em cron. É preciso confirmar qual existe na VM e manter apenas um mecanismo.
4. **Não há alerta de falha de backup.** Se o dump, a criptografia ou a publicação na share falharem, ninguém é avisado até precisar restaurar.
5. **O restore não tem snapshot de segurança automático** antes de substituir o banco.
6. **O restore não valida o conteúdo antes de parar a aplicação** (por exemplo, se o SQL tem `CREATE TABLE`, se o tamanho é plausível, se há espaço em disco).
7. **O restore não roda verificação pós-importação** (contagem de tabelas/registros, `manage.py check`, HTTP 200).
8. **Fechamento e anulação de fatura também não têm auditoria**, além do pagamento.
9. **A exportação não tem teste automatizado** e foi a única função que falhou na rodada de QA.
10. **Não há endpoint de saúde, logs estruturados ou CI**; a validação depende de execução manual na VM.
11. **Não há tela de troca de senha** fora do admin. Se o admin for desativado, é preciso criar essa tela antes.
12. **CSP é inviável sem refatorar o frontend:** `base.html` tem script inline, há 8 handlers inline (`onchange`, etc.) e 17 estilos inline.
13. **A exportação e a importação não são simétricas:** o ZIP é só de consulta; não existe importador para restaurar o arquivo.
14. **A memória de categorias da importação não tem prioridade explícita**; regras concorrentes podem ficar ambíguas.
15. **Não há desfazer de lote de importação**; um erro de mapeamento exige cancelar movimentação por movimentação.
16. **Ajustes de saldo ficam fora do cálculo** porque o modelo não informa direção; isso é uma lacuna funcional, não só de UI.

## 4. Achados adicionais priorizados

### P0 — antes de qualquer nova funcionalidade

- Corrigir o caminho real de restauração e testá-lo.
- Garantir que falha de restore não deixe a aplicação parada.
- Fechar o admin ou torná-lo somente leitura.
- Compartilhar o contador de tentativas de login entre workers.
- Definir e testar a frequência real de backup (RPO).
- Criar alerta de falha de backup.

### P1 — confiança e uso diário

- Auditoria de pagamento/fechamento/anulação de fatura.
- Busca e filtros em movimentações.
- Formatação monetária com milhar e sinal.
- Fontes e contrastes acessíveis.
- Mobile sem rolagem horizontal.
- Contas a pagar/alertas de vencimento.
- Conciliação por conta.
- Teste da exportação.
- Tela de troca de senha.
- CI mínimo e teste local sem depender da VM.

### P2 — evolução

- Gráficos de evolução, previsto × realizado e categorias.
- Relatórios com período personalizado e exportação.
- Recorrências de receitas/despesas.
- Importação de fatura em OFX/CSV, confiança e desfazer lote.
- Melhorias no lançamento por texto.
- Refatoração de `views.py` e performance.
- CSP e hardening.

## 5. Roteiro por fases

### Fase 0 — Preparar o terreno

**Objetivo:** garantir que cada mudança seja rastreável, reversível e feita sobre uma base limpa.

**Esforço:** 0,5 a 1 dia.

**Passos:**

1. Criar uma branch de trabalho, por exemplo `melhoria/2026-12-13-blindagem`.
2. Confirmar que o remote é privado e que a branch `main` está protegida.
3. Criar uma tag do estado atual (por exemplo `v1.0-homologada-2026-12-13`).
4. Gerar um backup manual do banco **antes** de qualquer alteração.
5. Comparar os dois arquivos de conflito com os originais e removê-los somente depois de confirmar que não são referenciados:
   - `dashboard/card_services (# Edit conflict 2026-12-11 ...).py`
   - `static/css/app (# Edit conflict 2026-12-12 ...).css`
6. Adicionar `CHANGELOG.md` e este roteiro ao repositório.
7. Registrar no README o fluxo de trabalho: branch → teste → evidência → deploy.

**Critérios de aceite:**

- `git status` limpo.
- Tag criada.
- Backup manual existente e verificável.
- Nenhum arquivo de conflito restante.
- `python manage.py check` sem erros no ambiente da VM/CI.

### Fase 1 — Restauração confiável (P0)

**Objetivo:** fazer o caminho de emergência restaurar dados de verdade, falhar de forma segura e nunca deixar a aplicação parada.

**Esforço:** 2 a 3 dias.

**Passos:**

1. **Pré-verificações antes de parar qualquer coisa:**
   - executar como root;
   - confirmar `/opt/finapp`, `.env` e a share de backup;
   - validar `MYSQL_DATABASE` com regex (letras, números, `_` e `-`);
   - verificar `age`, `gzip`, `mysql`, `docker compose`;
   - descriptografar e testar o gzip;
   - confirmar que o SQL não está vazio e contém `CREATE TABLE`;
   - conferir espaço livre em `/var/tmp` e no volume do MySQL.
2. **Snapshot de segurança:** gerar um dump do banco atual antes de substituir, com timestamp e validação de integridade.
3. **Parada controlada:** parar `web` e `proxy`; instalar um `trap` que **sempre** reinicie os containers ao sair, inclusive em erro.
4. **Restauração explícita:**
   - criar o banco com `utf8mb4` se ele não existir;
   - importar com o nome do banco selecionado;
   - remover `--force` para que qualquer erro interrompa;
   - decidir entre recriar o banco (mais limpo) ou restaurar em banco temporário e trocar (mais seguro para o futuro).
5. **Validação pós-restauração:**
   - contar tabelas e registros-chave;
   - rodar `python manage.py check`;
   - rodar `python manage.py migrate --noinput` (idempotente);
   - subir a aplicação e exigir HTTP 200 em `/entrar/`.
6. **Rollback automático:** se a validação falhar, restaurar o snapshot de segurança e reiniciar a aplicação; sair com código diferente de zero e mostrar instruções.
7. **Modo de teste não destrutivo:** adicionar `--verify-only` ou um `test-restore.sh` que exercite **o mesmo caminho de importação** em um banco temporário, sem tocar no banco ativo.
8. **Agendamento e monitoramento:**
   - manter um único mecanismo (cron **ou** systemd), documentado;
   - definir frequência real: recomendado **diário** (RPO de 24 h), com retenção de 30 dias e pelo menos 3 cópias;
   - gravar status da última execução e alertar em caso de falha;
   - confirmar que a cópia sai da VM e chega à share/Drive;
   - testar restauração trimestralmente.

**Correção mínima esperada no comando de importação:**

```bash
docker compose exec -T db sh -ec \
  'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --user=root "$MYSQL_DATABASE"'
```

Sem `--force`. Se o banco for recriado, usar `DROP DATABASE`/`CREATE DATABASE` com confirmação e snapshot prévio.

**Critérios de aceite:**

- Restaurar um backup conhecido em ambiente isolado usando o **mesmo script** de emergência.
- Contagens de tabelas e registros compatíveis com o backup.
- Aplicação responde HTTP 200 após a restauração.
- Backup corrompido ou incompleto aborta **antes** de parar a aplicação.
- Falha no meio do processo reinicia a aplicação e preserva o snapshot de segurança.
- Documentação e evidências atualizadas.

**Risco:** alto (operação destrutiva). Executar em janela de manutenção e com aprovação explícita.

### Fase 2 — Admin e limitação de login (P0/P1)

**Objetivo:** impedir que o admin contorne as regras e que o login seja atacado sem limite efetivo.

**Esforço:** 1 a 2 dias.

> **Status em 2026-12-14:** implementada. O admin fica desativado por padrão, a troca de senha ocorre em `/senha/` e o limitador usa a tabela de cache compartilhada, cobrindo também `/admin/login/`. Veja `docs/SEGURANCA_ACESSO.md`.

**Passos:**

1. Decidir entre:
   - **recomendado:** desativar `/admin/` em produção por padrão (`ENABLE_ADMIN=false`) e criar tela de troca de senha; ou
   - manter o admin apenas para superusuário, com todos os modelos financeiros em modo somente leitura e sem permissão de exclusão.
2. Se o admin ficar:
   - remover edição/exclusão de `FinancialMovement`, `FinancialAccount`, `Category`, `CardInvoice`, `CardInvoicePayment`, `CardTransaction`, `CardPurchase`, `PrepaidCardEntry` e auditorias;
   - impedir exclusão de auditorias;
   - exigir superusuário;
   - limitar `/admin/login/` também.
3. Trocar o contador em memória por um contador compartilhado:
   - `DatabaseCache` com `createcachetable`, ou
   - modelo `LoginAttempt` com IP + usuário, janela e contador atômico.
4. Aplicar o limite em `/entrar/` e `/admin/login/`; manter `Retry-After` e mensagem clara.
5. Garantir que o IP venha do proxy confiável (Caddy) e não de um `X-Forwarded-For` forjado pelo cliente.
6. Registrar tentativas falhas e sucessos em log, sem senha.
7. Adicionar tela de troca de senha e, se possível, encerrar todas as sessões.

**Critérios de aceite:**

- Com dois workers, a 6ª tentativa é bloqueada (teste de integração na VM).
- `/admin/` retorna 404 ou é somente leitura, conforme a decisão.
- Nenhum modelo financeiro pode ser alterado/excluído pelo admin.
- Testes automatizados do limitador e das permissões.

### Fase 3 — Auditoria de faturas (P1)

**Objetivo:** dar às faturas o mesmo nível de histórico que movimentações, compras, dívidas e objetivos já têm.

**Esforço:** 2 dias.

**Passos:**

1. Criar `CardInvoicePaymentAudit` e `CardInvoiceAudit` com `action` (`created`, `updated`, `cancelled`, `closed`, `voided`), `before`, `after`, usuário e data.
2. Gerar migrações e registrar no admin em modo somente leitura.
3. Envolver criação, edição, cancelamento, fechamento e anulação em `transaction.atomic()` e `select_for_update()` quando houver concorrência.
4. Criar telas de histórico e links nas listas/formulários.
5. Registrar também alterações de valor/data/conta do pagamento, não só o cancelamento.
6. Testar: editar pagamento, cancelar, fechar, anular, tentar pagar fatura anulada, tentar cancelar com pagamento ativo.

**Critérios de aceite:**

- Toda alteração de fatura/pagamento gera auditoria.
- O histórico é visível e não pode ser apagado pela interface.
- Saldos continuam corretos e sem dupla contagem.
- Testes cobrem os fluxos acima.

> **Implementação e validação (2026-12-14):** `CardInvoiceAudit` usa as ações `closed` e `voided`; `CardInvoicePaymentAudit` usa `created`, `updated` e `cancelled`. Cada entrada guarda `before`/`after` em JSON, usuário e data. Fechamento e anulação usam `transaction.atomic()` e `select_for_update()`; o pagamento também roda em transação. A lista de faturas ganhou o link **Histórico**, que abre a tela com os eventos da fatura e do pagamento. Na VM, um cartão temporário (fechamento dia 5) percorreu fechar → pagar → alterar data → cancelar pagamento → anular; o histórico mostrou os cinco eventos e pagar a fatura anulada retornou `404`. Dados de teste removidos depois (compra cancelada e cartão desativado).

### Fase 4 — Busca e filtros em movimentações (P1)

**Objetivo:** transformar a lista em uma ferramenta de consulta diária.

**Esforço:** 2 a 3 dias.

**Passos:**

1. Definir o contrato de filtros:
   - `q` (descrição/original/normalizada);
   - `tipo` (receita, despesa, transferência, ajuste, estorno);
   - `conta` (origem ou destino);
   - `categoria`;
   - `situacao` (previsto, pendente, confirmado, conciliado, cancelado);
   - `origem` (manual, conversa, importação);
   - `mes`/`ano` ou `de`/`ate`.
2. Implementar a consulta em um helper/serviço para não engordar ainda mais `views.py`.
3. Preservar os filtros na paginação e permitir limpar tudo.
4. Mostrar contagem de resultados e soma do período filtrado.
5. Criar estados vazios específicos (“nenhum resultado para estes filtros”).
6. No mobile, colocar os filtros em um painel recolhível.
7. Repetir o padrão, depois, em compras do cartão, faturas, dívidas e importações.
8. Testar cada filtro isolado, combinações, paginação, parâmetros inválidos e isolamento por usuário.

**Critérios de aceite:**

- A URL é compartilhável e reproduz o filtro.
- A paginação mantém os filtros.
- Consultas usam `select_related` e não geram N+1.
- Testes cobrem os cenários acima.

### Fase 5 — Dinheiro, legibilidade e mobile (P1)

**Objetivo:** deixar os números fáceis de ler e a interface confortável no computador e no celular.

**Esforço:** 3 a 4 dias.

**Passos:**

1. Criar um filtro/template tag `brl` (ou equivalente) para formatar moeda com:
   - separador de milhar;
   - duas casas decimais;
   - sinal negativo consistente;
   - zero e nulo tratados.
2. Substituir os 50 usos de `floatformat` por esse filtro onde for dinheiro; manter `floatformat` para percentuais e quantidades.
3. Elevar a escala tipográfica: conteúdo em 14 px, texto auxiliar mínimo de 12 px; remover 8–11 px de texto.
4. Revisar contrastes para AA (4,5:1 em texto normal), incluindo `#aaa2a3`, `#827b80` e equivalentes.
5. Adicionar foco visível, link “pular para o conteúdo”, `aria-current` na navegação, legendas e escopos em tabelas e resumo de erros em formulários.
6. Revalidar a matriz mobile: 360, 390, 681, 693, 768, 900, 1.024 e 1.280 px, sem `document.scrollWidth > viewport`.
7. Renomear “Lançar por IA” para **“Lançar por texto”** (ou “Registro rápido”) em menu, painel, README e docs; manter o texto explicando que a interpretação é local e baseada em regras.

**Critérios de aceite:**

- `3500,00` passa a aparecer como `3.500,00`.
- Nenhum texto de conteúdo abaixo de 12 px.
- Contraste AA nos textos principais.
- Nenhuma rolagem horizontal nas larguras testadas.
- Nome do recurso consistente e honesto.

> **Implementação local (2026-12-14):** filtro `brl`/`date_br` criado e aplicado a todos os valores monetários (percentual de juros mantido com `floatformat:4`); `accessibility.css` eleva textos auxiliares para no mínimo 12 px e conteúdo/tabelas para 14 px, escurece a paleta para contraste AA, adiciona foco visível com `outline`, link de salto, `aria-current`, `scope="col"`/`caption` nas tabelas e resumo de erros nos formulários. “Lançar por IA” virou **“Lançar por texto”** em menu, painel, tela, README e docs, com texto explicando a interpretação local por regras. A matriz exata de larguras foi tentada no navegador da VM (360–1.280 px), mas a ferramenta disponível não emula dispositivo e o `X-Frame-Options: DENY` impede o método via iframe; a viewport de 650 px foi verificada sem rolagem horizontal e o Lighthouse marcou acessibilidade 100. A conferência em dispositivo real fica como pendência menor.

### Fase 6 — Contas a pagar, alertas e conciliação (P1)

**Objetivo:** responder “o que vence agora e o que ainda está pendente?” em uma só tela.

**Esforço:** 3 a 4 dias.

**Passos:**

1. Criar um serviço `upcoming_obligations(user, as_of, days=30)` reunindo:
   - movimentações previstas/pendentes por vencimento ou competência;
   - faturas abertas/vencidas;
   - pagamentos de dívidas;
   - aportes de objetivos;
   - movimentações confirmadas sem liquidação;
   - importações que precisam de revisão;
   - projeção consolidada negativa.
2. Criar uma tela “Pendências” com filtros por período e links para a origem.
3. Adicionar um cartão no painel e um contador no menu.
4. Criar a conciliação por conta: saldo inicial + entradas − saídas = saldo final, com itens pendentes destacados.
5. Definir alertas simples: vencido, vence em 7 dias, vence em 30 dias, orçamento acima de 100%, saldo projetado negativo.
6. Testar datas-limite, virada de mês, faturas pagas, itens cancelados e isolamento por usuário.

**Critérios de aceite:**

- Nenhum item aparece duplicado.
- Cada alerta leva ao registro de origem.
- A conciliação fecha com os saldos do painel.
- Testes cobrem os cenários de data e status.

> **Implementação local (2026-12-14):** serviço `upcoming_obligations(user, as_of, days=30)` em `services.py` reunindo os sete tipos de item (movimentos previstos/pendentes por `due_date` ou competência, faturas fechadas não pagas, parcelas planejadas de dívidas, aportes planejados, confirmadas sem liquidação, importações não importadas, orçamento acima de 100% e saldo projetado negativo via `dashboard_snapshot`), com movimentos vinculados a dívida/aporte excluídos da lista genérica para não duplicar. Tela `/pendencias/` com filtros de período e “somente vencidas”, alertas classificados e link para a origem; contador no menu via context processor leve (`pending_summary`), cartão no painel e conciliação por conta espelhando `_balances_as_of` (inclui pagamentos de fatura e recargas pré-pagas; ajustes fora, como no painel). 11 testes novos; suíte local com 71 testes OK. **Validado na VM (2026-12-14):** 71 testes aprovados e conferência no navegador em `/pendencias/` (badge e cartão com 6 itens, conciliação fechando com o painel, alerta de saldo projetado negativo, menor fonte de 12 px, zero erros de console).

### Fase 7 — Gráficos e relatórios (P2)

**Objetivo:** mostrar tendência e distribuição sem depender de serviços externos.

**Esforço:** 4 a 5 dias.

**Passos:**

1. Criar serviços de séries:
   - receitas, despesas e resultado nos últimos 12 meses;
   - previsto × realizado do orçamento;
   - distribuição por categoria;
   - evolução do saldo consolidado;
   - projeção versus realizado.
2. Renderizar gráficos no servidor (SVG) ou com barras CSS, sempre com tabela acessível equivalente.
3. Adicionar filtros por período, conta, cartão e categoria.
4. Incluir comparação com mês anterior/ano anterior e exportação CSV do relatório.
5. Criar estilo de impressão.
6. Testar séries com dados vazios, valores negativos, meses sem movimento e limites de data.

**Critérios de aceite:**

- Nenhuma requisição externa.
- Gráficos determinísticos e acessíveis.
- Números conferem com os relatórios atuais.
- Testes das séries.

> **Implementação local (2026-12-14):** página `/graficos/` com SVG gerado no servidor (barras de receitas/despesas + linha do resultado em 12 meses; linha do saldo consolidado), barras CSS para distribuição por categoria e previsto × realizado, projeção × realizado via `dashboard_snapshot`, comparação com mês anterior e mesmo mês do ano anterior, filtros por período/conta/cartão/categoria, tabela acessível em `<details>` para cada gráfico, exportação CSV (`/graficos/exportar.csv`) e `@media print` com tabelas expandidas. Serviços novos em `services.py` reutilizam as definições de `financial_report_snapshot`/`dashboard_snapshot` (teste confere a igualdade dos totais). 10 testes novos; suíte local com 92 testes OK. **Validado na VM (2026-12-14):** 92 testes aprovados e conferência no navegador — números conferindo com Relatórios, CSV correto e, após a correção de localização (`|unlocalize`) nos atributos dos gráficos, console zerado com as barras renderizadas.

### Fase 8 — Recorrências de receitas e despesas (P2)

**Objetivo:** parar de relançar manualmente aluguel, salário, assinaturas e contas fixas.

**Esforço:** 3 a 4 dias.

**Passos:**

1. Criar `RecurringMovement` com tipo, valor, conta, categoria, dia do mês, início, fim, ativo e nota.
2. Gerar movimentações **previstas** de forma idempotente, com restrição única por competência.
3. Não reescrever meses encerrados; alterações valem para o futuro.
4. Criar CRUD, lista, pausar/encerrar e ação “gerar próximo mês”.
5. Rodar por comando de gerenciamento/cron, com log e opção de simulação.
6. Auditar criação, alteração e cancelamento.
7. Testar fevereiro, meses de 31 dias, fim de recorrência, geração repetida e isolamento.

**Critérios de aceite:**

- Rodar duas vezes não duplica.
- Meses fechados permanecem intactos.
- A previsão aparece no painel e no orçamento.
- Testes cobrem os casos acima.

> **Implementação local (2026-12-14):** modelo `RecurringMovement` com auditoria própria e migração `0020_recurring_movement` (inclui `recurring_movement` no movimento e restrição única por competência); geração idempotente em `dashboard/recurring_services.py` (dia ajustado ao fim do mês, respeito a início/término, dry-run); CRUD completo em `/recorrencias/` (criar, editar, pausar/reativar, encerrar, gerar próxima competência e gerar mês) com auditoria de todas as alterações; comando `generate_recurring_movements` (`--month`, `--dry-run`, `--username`) para cron, documentado em `docs/RECORRENCIAS.md`. Movimentos gerados são previstos/pendentes e aparecem em Pendências, na projeção do painel e nos gráficos. 10 testes novos; suíte local com 102 testes OK. **Validado na VM (2026-12-14):** 102 testes aprovados e conferência no navegador com regra temporária — gerar o mês criou 1 previsão, repetir ignorou a competência sem duplicar, a previsão apareceu em Pendências e o encerramento preservou o gerado.

### Fase 9 — Importação e lançamento por texto (P2)

**Objetivo:** reduzir digitação e tornar a importação recuperável.

**Esforço:** 4 a 5 dias.

**Passos:**

1. Importação:
   - suportar OFX de fatura de cartão;
   - mostrar confiança da sugestão;
   - permitir edição em lote;
   - dar prioridade explícita às regras de memória;
   - criar “desfazer lote” que cancela as movimentações criadas e mantém auditoria;
   - melhorar duplicidade (tolerância de data/valor quando fizer sentido);
   - gerar relatório do lote.
2. Lançamento por texto:
   - manter o nome “Lançar por texto”;
   - ampliar a prévia com confiança e campos não reconhecidos;
   - permitir desfazer a última ação;
   - cobrir mais casos no parser determinístico.
3. Testes com fixtures de bancos diferentes, reimportação, desfazer e permissões.

**Critérios de aceite:**

- Nenhuma gravação silenciosa.
- Desfazer lote funciona e é auditável.
- Importação repetida não duplica.
- Testes de regressão para cada formato.

> **Implementação local (2026-12-14):** importação — parser OFX aceita `<CCSTMTRS>` com linhas marcadas por tipo e cartão de destino no mapeamento virando compras no cartão (pagamentos/estornos ignorados); confiança da sugestão por linha com prioridade memória exata > memória similar (Jaccard ≥ 0,5) > padrão; edição em lote de categoria persistida como sobrescrita; desfazer lote cancelando movimentos/compras criadas com auditoria (compras em fatura fechada preservadas) e status `undone` (migração 0021); duplicidade com tolerância de ±2 dias também contra compras do cartão; relatório do lote em página e CSV com o desfecho por linha. Lançamento por texto — confiança por campo e nomes não reconhecidos na prévia, casos `boleto` e `vencimento/vence dia N`, e desfazer a última ação pelo painel (movimento ou compra parcelada, com auditoria). 10 testes novos (+ OFX de cartão); suíte local com 112 testes OK. **Validado na VM (2026-12-14):** 112 testes aprovados e conferência no navegador — OFX de fatura importado só com as compras (pagamento ignorado), categoria em lote, relatório com desfechos, desfazer lote cancelando com auditoria; prévia por texto do boleto com confiança por campo e desfazer a última ação pelo painel.

### Fase 10 — Refatoração, performance e CI (P2/P3, contínuo)

**Objetivo:** reduzir o custo de manutenção e detectar regressões antes da VM.

**Esforço:** contínuo; começar com 2 a 3 dias.

**Passos:**

1. Dividir `views.py` por domínio (`movements.py`, `cards.py`, `debts.py`, `goals.py`, `imports.py`, `reports.py`, `accounts.py`) mantendo as URLs e o comportamento.
2. Extrair regras para serviços e adicionar type hints/docstrings onde ajudar.
3. Criar orçamento de queries com `assertNumQueries` para painel, relatórios e listas.
4. Adicionar índices compostos conforme as consultas reais:
   - `FinancialMovement(user, account, competence_date)`;
   - `FinancialMovement(user, category, competence_date)`;
   - `FinancialMovement(user, movement_type, competence_date)`;
   - `CardTransaction(user, status, purchase_date)`;
   - `CardInvoice(user, card, due_date)`;
   - `CardInvoicePayment(user, paid_date)`;
   - `DebtPayment(user, date)`;
   - `GoalContribution(user, date)`.
5. Criar CI no GitHub Actions com MySQL 8.4: `manage.py check`, testes e `pip-audit`.
6. Criar configuração de banco local (SQLite ou MySQL via Docker) para testes rápidos no Windows.
7. Fixar dependências e separar `requirements-dev.txt`; usar `ruff check` sem reformatar o código inteiro.
8. Medir performance com volume sintético antes de otimizar.

**Critérios de aceite:**

- Suíte verde no CI.
- Nenhuma mudança de comportamento na divisão de views.
- Orçamento de queries definido e respeitado.
- Dependências auditadas.

### Fase 11 — CSP, hardening e operação (P2)

**Objetivo:** fechar a última camada de defesa do navegador e profissionalizar a operação.

**Esforço:** 3 a 4 dias.

**Passos:**

1. Mover o script inline de `base.html` para `static/js/app.js`.
2. Substituir os 8 handlers inline (`onchange`, etc.) por `addEventListener`.
3. Substituir os 17 estilos inline por classes ou variáveis CSS.
4. Adicionar CSP em modo `Report-Only`, corrigir violações e depois aplicar:
   - `default-src 'self'`;
   - `script-src 'self'`;
   - `style-src 'self'`;
   - `img-src 'self' data:`;
   - `connect-src 'self'`;
   - `frame-ancestors 'none'`;
   - `base-uri 'self'`;
   - `form-action 'self'`.
5. Adicionar `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Referrer-Policy` e revisar cookies/sessão.
6. Criar endpoint `/saude/` que verifica banco e responde sem dados sensíveis.
7. Adicionar logs estruturados e alerta de falha de backup.
8. Definir RPO/RTO, testar restauração trimestral, verificar cópia offsite e rotação da chave.
9. Trocar o deploy por Git (em vez de share do Google Drive), com backup pré-deploy, migração, smoke test e rollback.
10. Revisar segredos, menor privilégio do usuário MySQL e desativar admin.

**Critérios de aceite:**

- CSP aplicada sem violações nas telas principais.
- `/saude/` responde 200 e detecta banco fora.
- Alerta de backup testado.
- Restauração trimestral documentada.
- Deploy reproduzível por Git.

## 6. Sequência recomendada

| Ordem | Fase | Por quê | Esforço |
|---:|---|---|---|
| 1 | 0 — Preparar | Rastreabilidade e segurança do trabalho | 0,5–1 dia |
| 2 | 1 — Restore | Evita perda de dados e indisponibilidade | 2–3 dias |
| 3 | 2 — Admin/login | Fecha acesso indevido e força bruta | 1–2 dias |
| 4 | 3 — Auditoria de faturas | Confiança nos registros | 2 dias |
| 5 | 4 — Busca/filtros | Maior ganho diário | 2–3 dias |
| 6 | 5 — Dinheiro/legibilidade/mobile | Números e telas confiáveis | 3–4 dias |
| 7 | 6 — Pendências/conciliação | Responde “o que vence?” | 3–4 dias |
| 8 | 7 — Gráficos/relatórios | Entendimento e comparação | 4–5 dias |
| 9 | 8 — Recorrências | Menos digitação | 3–4 dias |
| 10 | 9 — Importação/texto | Menos retrabalho e recuperação | 4–5 dias |
| 11 | 10 — Refatoração/CI | Sustentação | contínuo |
| 12 | 11 — CSP/operação | Defesa e continuidade | 3–4 dias |

**Primeira semana sugerida:** Fases 0, 1 e 2. Não começar filtros antes de o restore estar confiável.

## 7. Protocolo de cada entrega

Para cada fase:

1. Criar branch `melhoria/<fase>-<descricao>`.
2. Escrever o critério de aceite e, quando houver backend, um teste que falhe primeiro.
3. Implementar a menor fatia vertical que atenda ao critério.
4. Rodar local/CI:
   - `python manage.py check`;
   - testes de `dashboard`;
   - teste específico da fase.
5. Validar manualmente com dados fictícios.
6. Atualizar documentação e `CHANGELOG.md`.
7. Gerar backup antes do deploy.
8. Publicar na VM, rodar smoke test e conferir logs.
9. Registrar evidência (saída de teste, HTTP, contagens).
10. Só então merge na `main` e tag.

Comando de teste na VM:

```bash
cd /opt/finapp
PW=$(grep -m1 '^MYSQL_ROOT_PASSWORD=' .env | cut -d= -f2-)
docker compose run --rm --no-deps \
  -e MYSQL_USER=root -e MYSQL_PASSWORD="$PW" \
  web python manage.py test dashboard --verbosity=1
```

## 8. Decisões que precisam de confirmação

1. **Admin:** desativar em produção (recomendado) ou manter somente leitura para superusuário?
2. **Backup:** o padrão diário (RPO de 24 h) já está implementado no branch; confirmar retenção de 30 dias/3 cópias e definir o alerta de falha? 
3. **Restauração:** snapshot de segurança + recriar o banco (recomendado) ou restaurar em banco temporário e trocar depois?
4. **Deploy:** passar a publicar por Git (recomendado) em vez da share do Google Drive?
5. **Nome:** trocar “Lançar por IA” por “Lançar por texto” (recomendado)?
6. **CI:** usar GitHub Actions no repositório privado atual?
7. **Prioridade:** seguir a ordem acima ou antecipar filtros/legibilidade?

## 9. O que fica fora por enquanto

- Open Finance/conexão bancária automática.
- Multiusuário/família e permissões complexas.
- Multi-moeda de verdade (o campo existe, mas a interface assume BRL).
- PWA/offline e aplicativo mobile nativo.
- IA externa (privacidade e custo ainda não justificam).
- Importador do ZIP de exportação.
- Notificações por e-mail/WhatsApp.

Esses itens voltam ao backlog depois que as fases P0–P2 estiverem estáveis.
