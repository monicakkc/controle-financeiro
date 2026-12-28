# Changelog

## [Não publicado] — 2026-12-16 (Tipo de conta de aplicação e grupos na Visão do mês)

### Adicionado

- **Novo tipo de conta “Conta de aplicação”** (`investment`) no cadastro de contas, ao lado de conta corrente, dinheiro e cartão pré-pago. O tipo antigo “Conta bancária” passou a se chamar **“Conta corrente”** (o código interno `bank` não mudou; contas existentes são reclassificadas editando cada conta). Migração `0023` (só choices/rótulos).
- **Visão do mês agrupada por tipo:** a lista “Contas e saldos” mostra um grupo por tipo presente (Conta corrente, Conta de aplicação, Dinheiro, Cartão pré-pago), cada um com subtotal de saldo anterior, atual e previsto; o consolidado do topo continua sendo a soma de todos os grupos. Serviço `dashboard_snapshot` expõe `account_groups` com os subtotais.
- **Cards do topo separados por tipo, sem somar:** a Visão do mês mostra uma seção de cards por tipo de conta presente (Conta corrente, Conta de aplicação, Dinheiro, Cartão pré-pago), cada uma com Saldo anterior, Receitas, Despesas, Resultado, Saldo atual e Saldo projetado próprios — nenhum total somado entre tipos aparece no topo. Receitas/despesas de cada seção são as dos lançamentos naquele tipo (estornos abatem a despesa do mesmo tipo); compras de cartão de crédito e consumo de pré-pago ficam na seção própria “Cartões” (só Despesas e Resultado) e lançamentos sem conta na seção “Sem conta”, quando existirem.
- **Cartões agrupados numa linha na Visão do mês:** a seção “Cartões” mostra na mesma grade um card de despesas por cartão de crédito cuja **fatura vence no mês exibido** (mesma regra da tela de Faturas: compras até o fechamento da fatura — compra após o fechamento entra na fatura seguinte, nunca na já fechada — identificado pelo nome no título), **um único** Resultado do mês com o resultado somado dos cartões de crédito (sem repetir o resultado em cada cartão), um card por pré-pago com o **saldo atual** (e as despesas do período no rodapé) e o Pendências ao lado.
- **Negativos e despesas em vinho:** a cor de valores negativos passou do vermelho `#b02a30` para o vinho do sistema (`var(--wine)`), e todos os valores de despesa — realizados e previstos — passaram a usar a nova classe `expense-value` (mesma cor) nas telas: Visão do mês, Movimentações, Orçamento, Relatórios, Gráficos (inclui barras e variações negativas), Compras e Faturas de cartão, Dívidas (parcelas/pagamentos), Pré-pagos, Pendências, recorrências e prévia/relatório de importação. Transferências, aportes de objetivos, saldo devedor informado e o total pago de fatura ficam neutros (não são despesa nova).
- A demonstração (`seed_demo`) usa a conta “Reserva” como conta de aplicação.
- Testes: `dashboard/tests/test_account_type_groups.py` (6).
- Correção de teste pré-existente: `test_accessibility_markup_is_present` segue o redirect da lista de movimentações sem parâmetros para o mês corrente.

### Removido

- **Lançar por texto e ditado por voz removidos a pedido:** o painel da Visão do mês, a página `/conversa/`, o parser de linguagem natural, o “Desfazer” do último lançamento por texto e todo o ditado (botão de microfone, gravação `MediaRecorder`, endpoint de transcrição Whisper e dependências) foram removidos do sistema. Os atalhos “+ Lançar” (menu e barra inferior mobile) agora apontam para o formulário de nova movimentação. Lançamentos seguem pelos formulários estruturados, pelo orçamento e pela importação de extratos, sem alteração nos demais fluxos.

### Corrigido

- **Compras do cartão pelo vencimento da fatura:** a listagem e os totais da tela “Compras do cartão” passaram a usar o mesmo ciclo da tela de Faturas (mês do vencimento, compras até o fechamento), em vez do mês de compra — compra após o fechamento não infla mais o total do mês nem aparece na lista daquele mês.
- **Recorrência futura conta como prevista antes de gerar:** competências ainda não geradas de recorrências ativas (ex.: IPVA em 5 parcelas, jan–mai/2027) aparecem como previstas virtuais na projeção da Visão do mês e em Pendências — sem gravar lançamento e sem duplicar quando a geração mensal criar o movimento. Antes, a regra só aparecia nos meses depois de gerada.
- **Tabela de faturas legível:** a tabela de 11 colunas não é mais espremida (cabeçalhos e datas quebravam no meio da palavra) — ganhou largura mínima de 1040 px com rolagem no container, fonte de 12 px nas células/cabeçalhos, valores sem quebra de linha e lista de compras com largura menor.
- **Proxy no compose:** o serviço `proxy` passou a buildar a imagem customizada (`Dockerfile.caddy`, com o plugin DuckDNS) e a receber `DUCKDNS_TOKEN` do `.env`. Antes, a imagem customizada era montada manualmente na VM e um `docker compose up` que recriasse o proxy com a imagem stock `caddy:2-alpine` derrubava o HTTPS (módulo `dns.providers.duckdns` não registrado / token ausente) — foi o que aconteceu no deploy desta rodada e foi corrigido na própria VM. `.env.example` documenta a variável.
- **Auditoria ponytail (correções):** evolução de saldo pré-carrega o histórico uma vez em vez de varrer todos os lançamentos 12× por abertura de Gráficos (`balance_evolution`); badge de pendências com cache de 60 s por usuário em produção; destino usual do orçamento olha só os últimos 180 dias em vez do histórico inteiro; helpers únicos para o período e a criação de movimentação do “lançar realizado” do orçamento; topbar virou um partial só (46 templates passaram a incluí-lo, a Visão do mês mantém a sua com a data); `psycopg` saiu da imagem da VM (foi para `requirements-demo.txt`, só a demo Vercel instala); novo `prune-docker.sh` para liberar disco de imagens não usadas nos deploys.

### Validação na VM (2026-12-16)

- Backup pré-deploy `finapp-mysql-20261216T170959Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy-20261216.tar.gz`; deploy do commit `560a9c4` via tarball SSH; migração `0023` aplicada na subida do container.
- Suíte completa na VM: **179 testes OK**. Smoke com usuário temporário (conta corrente + conta de aplicação + transferência entre elas): Visão do mês exibiu os grupos na ordem certa, com subtotais e valores conferidos; usuário temporário apagado ao final.
- Chave SSH temporária de deploy revogada ao final.
- Segundo deploy do dia (`c116b77`, cards do topo separados por tipo): backup pré-deploy `finapp-mysql-20261216T180656Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy2-20261216.tar.gz`; suíte completa na VM: **179 testes OK**; smoke com usuário temporário conferiu as separações por tipo nos cards do topo (receitas/despesas/resultado e saldos, com a linha “Cartões”); usuário temporário apagado ao final e chave SSH temporária revogada.
- Terceiro deploy do dia (`a298049`, topo refeito em seções de cards por tipo, sem somar): backup pré-deploy `finapp-mysql-20261216T184558Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy3-20261216.tar.gz`; suíte completa na VM: **179 testes OK**; smoke com usuário temporário conferiu as seções Conta corrente / Conta de aplicação / Cartões no topo e a ausência de total consolidado; usuário temporário apagado ao final e chave SSH temporária revogada.
- Quarto deploy do dia (`6d2ae49`, Pendências na grade dos Cartões): backup pré-deploy `finapp-mysql-20261216T190145Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy4-20261216.tar.gz`; suíte completa na VM: **179 testes OK**; smoke com usuário temporário conferiu o card Pendências ao lado de Despesas/Resultado de cartões (com compras no mês) e a grade própria quando não há compras; usuário temporário apagado ao final e chave SSH temporária revogada.
- Quinto deploy (`404ca27`, negativos e despesas em vinho): backup pré-deploy `finapp-mysql-20261217T202903Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy5-20261217.tar.gz`; suíte completa na VM: **179 testes OK**; smoke com usuário temporário conferiu a classe `expense-value` nos cards de despesas do painel e no card/linhas de Movimentações; usuário temporário apagado ao final e chave SSH temporária revogada.
- Sexto deploy (`64503c9`, Lançar por texto flexível A+B+C): backup pré-deploy `finapp-mysql-20261217T210842Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy6-20261217.tar.gz`; suíte completa na VM: **197 testes OK**; smoke com usuário temporário conferiu “paguei … no cartão” virando compra no cartão, a conversão na prévia e o valor por extenso; usuário temporário apagado ao final e chave SSH temporária revogada.
- Sétimo deploy (`806cbc1`, botão de microfone com permissão no clique e painel no topo): backup pré-deploy `finapp-mysql-20261217T213412Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy7-20261217.tar.gz`; suíte completa na VM: **198 testes OK**; smoke com usuário temporário conferiu o botão‑microfone (sem texto “Ditar”) no painel e em `/conversa/` e o painel “Lançar por texto” antes dos cards por tipo; usuário temporário apagado ao final e chave SSH temporária revogada.
- Oitavo deploy (`cb2ff0e`, remoção do Lançar por texto e do ditado): backup pré-deploy `finapp-mysql-20261217T221145Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy8-20261217.tar.gz`; suíte completa na VM: **175 testes OK** (arquivos removidos também foram apagados da VM/imagem, pois o tar não remove arquivos ausentes no pacote); smoke com usuário temporário conferiu painel/botão ausentes, `/conversa/` retornando 404 e o formulário de movimentação funcionando; usuário temporário apagado ao final e chave SSH temporária revogada.
- Nono deploy (`1bd72ba`, correções da auditoria ponytail): backup pré-deploy `finapp-mysql-20261217T224707Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy9-20261217.tar.gz`; `prune-docker.sh` rodado no deploy (disco de 604 MB/94% para 1,6 GB/83% livres) e `ALLOW_REGISTRATION=false` aplicado no `.env` da VM (cadastro público fechado; a suíte na VM roda com override `ALLOW_REGISTRATION=true` só no container de teste); suíte completa na VM: **176 testes OK**; smoke com usuário temporário conferiu `/registrar/` fechado, topbar nova e Gráficos/Orçamento respondendo; usuário temporário apagado ao final e chave SSH temporária revogada.
- Décimo deploy (`fb9763e`+`5702dce`, tabela de faturas legível e cartões separados na Visão do mês): backup pré-deploy `finapp-mysql-20261218T005210Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy11-20261218.tar.gz`; suíte completa na VM: **177 testes OK**; smoke com usuário temporário conferiu a seção por cartão de crédito, o card de saldo do pré-pago (R$ 220,00 no cenário), Pendências uma única vez e a tabela de faturas com a nova classe/fonte; usuário temporário apagado ao final e chave SSH temporária revogada.
- Décimo primeiro deploy (`a6151ce`, cartões em uma linha só com Resultado único): backup pré-deploy `finapp-mysql-20261218T010748Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy12-20261218.tar.gz`; suíte completa na VM: **178 testes OK**; smoke com usuário temporário (dois créditos + pré-pago) conferiu uma única seção “Cartões”, despesas por cartão, o Resultado único dos créditos (−R$ 100,00 no cenário), o saldo do pré-pago e Pendências uma vez; usuário temporário apagado ao final e chave SSH temporária revogada.
- Décimo segundo deploy (`85a34cf`, Visão do mês pela fatura que vence no mês): backup pré-deploy `finapp-mysql-20261228T163301Z.sql.gz.age` (share de backups remontada — mount FUSE estava velho) + snapshot `/root/finapp-pre-deploy13-20261218.tar.gz`; suíte completa na VM: **179 testes OK**; smoke com usuário temporário conferiu a fatura fechada de dezembro mostrando só o valor até o fechamento (compra pós-fechamento fora) e essa compra aparecendo na fatura de janeiro; usuário temporário apagado ao final e chave SSH temporária revogada.
- Décimo terceiro deploy (`43a82a1`, recorrência não gerada conta como prevista): backup pré-deploy `finapp-mysql-20261228T170327Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy14-20261228.tar.gz`; suíte completa na VM: **180 testes OK**; smoke com usuário temporário (regra IPVA jan–mai/2027, nada gerado) conferiu a projeção de maio com as 5 parcelas previstas (R$ 1.416,15), a de janeiro e a parcela em Pendências; usuário temporário apagado ao final e chave SSH temporária revogada.
- Décimo quarto deploy (`004ce69`, Compras do cartão pelo vencimento da fatura): backup pré-deploy `finapp-mysql-20261228T172337Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy15-20261218.tar.gz`; suíte completa na VM: **181 testes OK**; smoke com usuário temporário conferiu a lista/totais de julho sem a compra pós-fechamento e essa compra aparecendo no vencimento de agosto; usuário temporário apagado ao final e chave SSH temporária revogada.

## [Não publicado] — 2026-12-14 (Usabilidade: menu enxuto e telas)

### Alterado

- **Menu lateral simplificado (Opção A):** de 22 links para CTA “+ Lançar” + Visão do mês + 5 grupos recolhíveis (Movimentações, Cartões, Planejamento, Acompanhar, Cadastros e dados); renomeações para desambiguar (“Lançamentos recorrentes”, “Orçamento recorrente”, “Pré-pagos”); “Alterar senha” saiu do menu (já existe em Meu cadastro). Nenhuma URL mudou.
- **Painel:** KPIs antes da caixa de lançamento por texto; texto recolhível no celular; Resultado e Saldo projetado destacados com anel dourado; “Itens considerados…” virou “O que entra e sai até o fim do período”, recolhível no celular.
- **Barra inferior mobile:** Início · Lançamentos · ＋ Lançar · Cartões · Mais (abre a gaveta), só em telas ≤900 px e somente logado.
- **Formulários:** campos condicionais por tipo em movimentações (destino/direção/categoria) e no pré-pago (conta/categoria por operação), por apresentação apenas — mesmo POST.
- **Importação:** indicador de etapas 1 Arquivo → 2 Mapear colunas → 3 Revisar e confirmar.
- Avaliação completa em `docs/AVALIACAO_USABILIDADE_2026-12-14.md`.

## [Não publicado] — 2026-12-14 (Correções da rodada QA de usuário novo)

### Corrigido

- **Totais de movimentações (F02):** somas do filtro excluem cancelados e, sem filtro de situação, contam só realizados; previstos/pendentes só somam quando filtrados pela situação.
- **Limites (F03):** compra pré-paga realizada acima do saldo na data e compra de crédito que estoura o limite (uso aberto + compra) são recusadas com explicação do valor excedido.
- **Ajuste de saldo com direção (F04):** novo campo `adjustment_direction` (aumenta/reduz) aplicado a saldo atual, projeção, conciliação e pendências; ajustes antigos sem direção seguem sinalizados no painel até serem editados. Migração `0022`.
- **Auditoria de contas (F05):** criação, edição e ativação/desativação de conta geram `FinancialAccountAudit` (migração `0022`), com página de histórico por conta.
- **Cadastros inativos e exclusão de conta (F06):** conta, categoria e cartão inativos podem ser editados; “Meu cadastro” ganhou exclusão da própria conta com confirmação por senha (exporte antes).
- **Desfazer do Lançar por texto (F07):** o painel recupera a última movimentação por conversa direto do banco quando não há ação na sessão (nova sessão após logout).
- **Gráficos (F08):** variação percentual não é calculada sobre base zero/negativa (mostra “—”).
- **Período inválido e 404 (F09):** `?mes=13`/`abc` exibe aviso e cai para o mês atual; página 404 própria em português.
- **Textos (F10):** uma única mensagem para transferência inválida; erros de força de senha no campo Senha; tipo da importação em português na prévia; concordância “Saldo inicial registrado”.
- **Legibilidade (F11):** cinzas auxiliares escuros para contraste AA, alvos de toque de 44 px (menu, voz, botões primários), toast abaixo do cabeçalho e rótulo junto ao select nos filtros de Gráficos.
- Testes: `dashboard/tests/test_qa_correcoes.py` (17). Suíte completa: **129 testes aprovados**.

## [Não publicado] — 2026-12-14 (Cron das recorrências e matriz mobile)

### Adicionado

- `setup-recurring-cron.sh`: instala wrapper e cron mensal (`/etc/cron.d/finapp-recurring`, dia 1º às 06:00, log em `/var/log/finapp-recurring.log`), validando a instalação com `--dry-run` pelo padrão dos scripts existentes.
- `docs/MATRIZ_MOBILE.md`: mapa de breakpoints (560/680/900/1100), evidência medida a 650 px em 11 páginas (sem overflow, fonte mínima de 12 px, zero erros de console) e protocolo com snippet para completar as larguras exatas restantes (360–1.280 px) em navegador redimensionado/dispositivo real.

## [Não publicado] — 2026-12-14 (Fase 9)

### Adicionado

- **OFX de fatura de cartão:** o parser aceita `<CCSTMTRS>` (antes era rejeitado); no mapeamento escolhe-se o cartão de destino e as compras viram movimentações do cartão, enquanto pagamentos/estornos da fatura são ignorados.
- **Confiança das sugestões de categoria** na prévia de importação (Alta/Média/sem sugestão), com prioridade explícita: memória exata > memória similar (sobreposição de termos) > categoria padrão.
- **Edição em lote** na revisão: aplicar uma categoria a todas as linhas válidas sem categoria (e limpar a aplicação), persistida como sobrescrita por linha.
- **Desfazer lote** (`/importacoes/<id>/desfazer/`): cancela as movimentações e compras de cartão criadas pelo lote, com auditoria, e marca o lote como desfeito; compras em fatura fechada são preservadas e avisadas.
- **Relatório do lote** (`/importacoes/<id>/relatorio/`, com download CSV): desfecho e motivo de cada linha (importada, duplicidade, pagamento de fatura, inválida, não selecionada).
- **Duplicidade com tolerância:** além do vínculo por referência, valores iguais com mesma descrição em datas a até 2 dias são marcados como duplicidade provável (também contra compras já lançadas no cartão).
- **Lançamento por texto:** confiança por campo e campos não reconhecidos na prévia; casos novos (`boleto`, `vencimento/vence dia N`, pix por verbos existentes); botão **Desfazer** do último lançamento no painel, cancelando com auditoria.
- Testes em `dashboard/tests/test_import_improvements.py` (10) e OFX de cartão em `test_ofx.py`.

### Validação na VM (2026-12-14)

- Suíte completa na VM: **112 testes aprovados**.
- Conferência no navegador com OFX de fatura de exemplo (2 compras + 1 pagamento): mapeamento com cartão de destino, categoria aplicada em lote a 2 linhas, importação criou somente as compras no cartão, relatório do lote com o desfecho por linha e **desfazer o lote** cancelando as compras com auditoria (lote “Desfeita”).
- Lançamento por texto: “boleto … vencimento dia 20” gerou prévia planejada para 20/12/2026 com confiança Data=Média e Conta/Categoria=Baixa avisadas; confirmar criou a previsão, o painel mostrou o banner com **Desfazer** e o desfazer cancelou a movimentação preservando o histórico.

## [Não publicado] — 2026-12-14 (Fase 8)

### Adicionado

- Modelo `RecurringMovement` (tipo, valor, conta, categoria, dia do mês, início, término, ativo e nota) com auditoria (`RecurringMovementAudit`) e migração `0020_recurring_movement`.
- Geração **idempotente** de movimentações previstas em `dashboard/recurring_services.py`, com restrição única `(recorrência, competência)` no movimento gerado; meses já gerados nunca são reescritos.
- CRUD em `/recorrencias/`: criar, editar, pausar/reativar, encerrar, gerar a próxima competência de um item e gerar todas as previsões de um mês.
- Comando de gerenciamento `generate_recurring_movements` (`--month AAAA-MM`, `--dry-run`, `--username`) com log por usuário, para uso manual ou via cron — documentado em `docs/RECORRENCIAS.md`.
- Testes em `dashboard/tests/test_recurring_movements.py` (10): fevereiro/dia 31, geração repetida, início/término, simulação, pausa, encerramento, comando, auditoria e isolamento.

### Validação na VM (2026-12-14)

- Suíte completa na VM: **102 testes aprovados** (migração 0020 aplicada no start do container).
- Conferência no navegador com regra temporária de R$ 1,00: criação ativa com próxima geração em 15/12/2026; gerar o mês criou 1 previsão e a segunda geração ignorou a competência já gerada (sem duplicar); a previsão apareceu em Pendências como “Vence em até 7 dias”; encerrar preservou o movimento gerado.

## [Não publicado] — 2026-12-14 (Fase 7)

### Adicionado

- Página **Gráficos** (`/graficos/`, link no menu e em Relatórios): comparação com mês anterior e mesmo mês do ano anterior, tendência de receitas/despesas/resultado em 12 meses (SVG), evolução do saldo consolidado (SVG), distribuição por categoria, orçamento previsto × realizado e projeção × realizado — sempre com tabela equivalente.
- Serviços de séries em `dashboard/services.py` (`monthly_series`, `category_distribution`, `balance_evolution`, `budget_vs_actual`, `projection_vs_actual`, `charts_snapshot`) usando as mesmas definições dos Relatórios atuais.
- Filtros por período, conta, cartão e categoria na página de gráficos.
- Exportação CSV da página (`/graficos/exportar.csv`) com série mensal, saldos, distribuição e orçamento.
- Estilo de impressão: oculta menu/filtros e expande as tabelas dos gráficos no papel.
- Testes em `dashboard/tests/test_charts.py` (10): conferência com os relatórios atuais, meses vazios, virada de ano, valores negativos, filtros, CSV e isolamento por usuário.

### Validação na VM (2026-12-14)

- Suíte completa na VM: **92 testes aprovados**.
- Conferência no navegador: números conferindo com Relatórios/painel (dez/2026: receitas R$ 11.408,26, despesas R$ 4.512,94, resultado R$ 6.895,32), CSV exportado corretamente (pt-BR, `;`) e gráficos renderizados.
- Um bug de localização foi encontrado e corrigido na conferência: floats do SVG/barras saíam com vírgula decimal (`height="110,0"`), quebrando as barras e gerando 96 erros de console; resolvido com `|unlocalize` nos atributos numéricos e asserção de regressão nos testes. Após a correção: **zero erros de console** e barras visíveis (dezembro).

## [Não publicado] — 2026-12-14 (Cadastro de usuário e recuperação de senha)

### Adicionado

- Cadastro público de novo usuário em `/registrar/`, com link **Criar conta** na tela de login: apenas nome de usuário, email de recuperação (obrigatório e único) e senha com confirmação; a conta nova já entra logada.
- Tela **Meu cadastro** (`/minha-conta/`) para alterar nome, sobrenome e email de recuperação, com link no menu lateral.
- Fluxo de recuperação de senha (`/senha/recuperar/`, envio, confirmação e conclusão) usando o fluxo padrão do Django, com link **Esqueci minha senha** na tela de login.
- Configuração de email por ambiente (`EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`). Sem SMTP, o padrão é o backend de console: o link de recuperação vai para o log do container (simulação local documentada em `docs/SEGURANCA_ACESSO.md`).
- Testes em `dashboard/tests/test_user_registration.py` (11): cadastro e login automático, email duplicado, senha fraca, edição de perfil, fluxo completo de recuperação com email simulado, email desconhecido e token inválido.

### Validação local (2026-12-14)

- Suíte completa local (SQLite em memória): **82 testes OK**; 52/52 templates compilados.
- Falta validar na VM: suíte, cadastro de um usuário de teste e recuperação simulada pelo log do container.

## [Não publicado] — 2026-12-14 (Fase 6)

### Adicionado

- Serviço `upcoming_obligations(user, as_of, days=30)` em `dashboard/services.py`, reunindo movimentações previstas/pendentes, faturas abertas, pagamentos de dívidas, aportes de objetivos, movimentações confirmadas sem liquidação, importações para revisar, alertas de orçamento acima de 100% e de saldo projetado negativo — sem duplicar movimentos vinculados a dívidas/aportes.
- Tela **Pendências** (`/pendencias/`) com filtro por período (7/30/90/365 dias) e opção “somente vencidas”, alertas classificados (vencido, até 7 dias, até 30 dias, orçamento, saldo negativo) e link para o registro de origem de cada item.
- Contador de pendências no menu lateral (context processor `dashboard.context_processors.pending_badge`) e cartão **Pendências** no painel inicial.
- Conciliação por conta na mesma tela: saldo inicial + entradas − saídas = saldo final (mesma regra de `_balances_as_of`, conferida em teste contra o painel), com itens pendentes destacados por conta.
- Testes em `dashboard/tests/test_obligations.py` (11): datas-limite e virada de mês, faturas pagas/anuladas, deduplicação dívida/aporte, itens cancelados, isolamento por usuário e conciliação.

### Validação na VM (2026-12-14)

- Suíte completa na VM: **71 testes aprovados**.
- Conferência no navegador em `/pendencias/`: badge 6 no menu, cartão no painel, itens reais (sem liquidação, importações aguardando revisão e alerta de saldo projetado negativo −R$ 9,17 na Nubank) com link para a origem; conciliação da Santander fechando (R$ 3.046,72 + R$ 10,00 − R$ 20,00 = R$ 3.036,72); menor fonte computada de 12 px e nenhum erro de console.
- Três correções de texto aplicadas após a conferência (“itens”, “1 linha” e alerta próprio para importações) e revalidadas na VM (11 testes do módulo) e no navegador.

## [Não publicado] — 2026-12-14 (Fases 4 e 5)

### Adicionado

- Busca e filtros em movimentações (`q`, `tipo`, `conta`, `categoria`, `situacao`, `origem`, `de`/`ate`) em `dashboard/movement_filters.py`, com validação, preservação na paginação e painel recolhível no mobile.
- Totais do filtro (quantidade, entradas, saídas e transferências) e estado vazio específico quando nenhum resultado corresponde aos filtros.
- Filtro `brl` para moeda (`3.500,00`) e `date_br` para datas ISO (`dd/mm/aaaa`) em `dashboard/templatetags/formatting.py`, com testes em `dashboard/tests/test_formatting.py`.
- Resumo de erros no topo dos formulários (`templates/partials/form_errors.html`), com links para os campos destacados.

### Alterado

- Todos os valores monetários dos templates passaram a usar `|brl`; `floatformat` ficou apenas no percentual de juros em dívidas.
- Folha `static/css/accessibility.css`: escala mínima de 12 px (conteúdo e tabelas em 14 px), contrastes AA nos textos auxiliares, foco visível, link “Pular para o conteúdo”, `aria-current` no menu, `scope="col"` e legendas acessíveis nas tabelas.
- O recurso foi renomeado de “Lançar por IA” para **“Lançar por texto”** no menu, no painel, na tela de lançamento, no README e nos documentos; o texto explica que a interpretação é local e baseada em regras.
- O histórico da fatura exibe valores e datas no padrão brasileiro.

### Validação local e na VM (2026-12-14)

- `py_compile` aprovado nos módulos novos e alterados.
- Os 45 templates foram compilados pelo motor do Django sem erros.
- Nenhum `|floatformat:2` restante nos templates e nenhuma ocorrência de “Lançar por IA” nas telas.
- Na VM: suíte completa com 60 testes aprovados; conferência no navegador com valores em milhar (`R$ 11.408,26`), filtros de movimentações preservando `tipo` na URL, histórico da fatura com `R$ 1,00` e datas brasileiras, menor fonte computada de 12 px e Lighthouse com acessibilidade 100.
- A matriz exata de larguras mobile (360–1.280 px) ficou como pendência menor: a ferramenta de navegador não emula dispositivos e o `X-Frame-Options: DENY` impede medir via iframe; a viewport de 650 px foi verificada sem rolagem horizontal.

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
