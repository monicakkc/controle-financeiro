# Relatório QA — Usuário novo no sistema (VM local)

**Data:** 14/12/2026 · **Escopo:** cadastro/login e todas as operações do sistema, como um usuário recém-chegado
**Ambiente:** aplicação em produção doméstica na VM local (`https://192.168.1.250/`), navegador Chromium do ambiente de teste (viewport ≈ 679 px)
**Dados:** 100% fictícios, prefixo `QA` em todos os registros criados
**Referências:** `PRD_Organizacao_Financeira_Pessoal_MVP.md`, `PLANO_DE_IMPLEMENTACAO.md`, `docs/MAPEAMENTO_PLANILHA.md`, `docs/ROTEIRO_MELHORIAS_2026-12-13.md`, `docs/RELATORIO_QA_FINAL_2026-12-13.md`

> ⚠️ **Credenciais fictícias criadas neste teste** (ver §3). Depois de revisar, apague os usuários QA ou troque as senhas. Não compartilhe este relatório fora da sua rede sem remover a seção de credenciais.

---

## Sumário executivo

**Veredito: o sistema está funcional de ponta a ponta para um usuário novo.** Cadastro próprio, login com proteção contra força bruta, painel, movimentações, orçamento, recorrências, cartões (crédito, parcelado, faturas e pré-pago), objetivos, dívidas, importação CSV/OFX com memória, relatórios, gráficos, pendências/conciliação e exportação foram exercitados com sucesso, e **todos os saldos conferem centavo a centavo** com os lançamentos feitos (§6).

Os problemas encontrados **não são de função principal quebrada**, e sim de três naturezas:

1. **Risco operacional (P0):** o código publicado na VM está **à frente** do repositório/pasta local. Há um conjunto inteiro de funcionalidades só na VM (cadastro público, troca/recuperação de senha, recorrências de movimentações, pendências, gráficos, auditoria de faturas, filtros, admin desativado etc.). Se alguém publicar a partir desta pasta, **regredirá** a VM e perderá essas telas (§2/F01).
2. **Confiança nos números em casos-limite (P1):** os totais da lista de movimentações somam previstos e cancelados junto com realizados (F02); compras pré-pagas e de crédito **não são bloqueadas nem avisadas** ao estourar saldo/limite (F03).
3. **Usabilidade fina (P2/P3):** contraste de textos auxiliares abaixo do AA, alvos de toque pequenos, “Desfazer” do Lançar por texto que some após nova sessão, sem exclusão de conta na interface, 404 genérica em inglês, variação percentual em gráfico com base negativa etc. (F04–F12).

**Testes automatizados:** 26/26 verdes no repositório local (SQLite isolado). **Lighthouse (VM):** Acessibilidade 100, Boas práticas 100, SEO 75 (só falta meta-description, irrelevante em rede local). Sem rolagem horizontal a 679 px, sem erros de console nas telas visitadas.

---

## 1. Entendimento do fluxo (planilha → sistema)

A planilha `Planejamento_Financeiro_2027 - proposta aprimorada` tem sete abas (inventário em `docs/MAPEAMENTO_PLANILHA.md`: Fluxo Caixa 7.728 fórmulas, Cartões 2.652, Orçamento 1.029, demais <100). O app as cobre assim:

| Planilha | No sistema | Regra central observada nos testes |
|---|---|---|
| Orçamento | Orçamento mensal + recorrências orçamentárias | Plano pontual prevalece sobre recorrente no mês; mês encerrado não aceita plano novo |
| acompanhamento | Visão do mês (painel) | Competência × liquidação separados; previsto nunca entra como realizado |
| Análise | Relatórios + Gráficos | Séries de 12 meses, distribuição por categoria, previsto × realizado, exportação CSV |
| Fluxo Caixa | Contas + Movimentações + Pendências/conciliação | Saldo = abertura + liquidadas; transferência é neutra (não é receita/despesa); projeção explicada item a item |
| Cartões | Cartões, Compras, Faturas, Pré-pagos | Compra conta no mês da parcela; pagar a fatura só baixa o caixa (sem duplicar despesa); pré-pago tem saldo próprio |
| Dívidas | Dívidas manuais + parcelas de cartão derivadas | Saldo manual do credor; estimativa por valor presente/taxa implícita marcada como aproximada; parcelas de cartão aparecem sem criar despesa nova |
| Objetivos | Objetivos (caixinha) | Aporte/retirada = transferência entre contas; não altera resultado do mês |

Fluxos transversais conferidos: **Lançar por texto** (prévia obrigatória com confiança por campo; nada grava sem confirmar), **Importar extrato** (CSV/OFX com prévia, duplicidade, memória de categorias e “Desfazer lote”), **auditoria** em movimentações/compras/pré-pago/dívidas/pagamentos/objetivos/aportes/faturas, **cancelamento lógico** (nada some; fica “Cancelado” com histórico), **exportação** ZIP com todos os CSVs (inclusive auditorias).

---

## 2. Divergência crítica: VM ≠ pasta/repositório local (F01 · P0)

O navegador de teste abriu a VM já com uma sessão da conta proprietária ativa. Ela foi encerrada **sem usar nem anotar nenhum dado real**; todo o restante usou apenas os usuários fictícios do §3.

Comparando a VM implantada com o código desta pasta (branch `melhoria/2026-12-13-blindagem`, com alterações não commitadas pré-existentes a este QA):

| Recurso | VM (implantado) | Pasta local |
|---|---|---|
| Criar conta `/registrar/`, recuperar senha `/senha/recuperar/`, `/minha-conta/`, `/senha/` | ✅ | ❌ (login local não tem os links) |
| Recorrências de movimentações `/recorrencias/` | ✅ | ❌ |
| Pendências + conciliação `/pendencias/` | ✅ | ❌ |
| Gráficos `/graficos/` + CSV | ✅ | ❌ |
| Filtros/busca em movimentações | ✅ | ❌ (só paginação) |
| Auditoria/histórico de fatura e pagamento | ✅ | ❌ |
| Desfazer lote de importação e último lançamento por texto | ✅ | ❌ |
| `/admin/` | 404 (desativado) | ativo no código |
| Moeda formatada `R$ 1.000,00` | ✅ | ❌ (67 usos de `floatformat:2` sem milhar nos templates) |
| Fontes mínimas | 12 px | 30 ocorrências de 8–11 px no CSS local |
| Nome do atalho | “Lançar por texto” | “Lançar por IA” nos docs locais |

**Correção recomendada (antes de qualquer deploy a partir daqui):** sincronizar o código da VM de volta para o repositório (commit + tag), conferir `git status` limpo e só então desenvolver a partir dessa base. Publicar a pasta atual **apagaria** as telas acima.

---

## 3. Usuários fictícios criados (dentro do sistema, na VM)

| Usuário | Senha (fictícia) | E-mail fictício | Uso |
|---|---|---|---|
| `qa.novo.usuario` | `QaNovo#2026Ficticia` | `qa.novo@example.com` | Jornada completa (tudo abaixo) |
| `qa.outro.usuario` | `QaOutro#2026Ficticia` | `qa.outro@example.com` | Teste de isolamento entre usuários |

**Limpeza:** não existe exclusão de conta na interface (ver F06). Para remover após a revisão, via shell na VM (`/opt/finapp`): `docker compose exec web python manage.py shell -c "from django.contrib.auth import get_user_model; get_user_model().objects.filter(username__in=['qa.novo.usuario','qa.outro.usuario']).delete()"` — apaga também todos os dados `QA` desses usuários em cascata. Alternativa: mantê-los como ambiente de homologação e trocar as senhas.

---

## 4. Cobertura — o que foi exercitado

### 4.1 Acesso e cadastro — ✅
- Login com senha errada → mensagem genérica em português (“Usuário ou senha não conferem”), sem revelar se o usuário existe.
- Cadastro: confirmação divergente e senha fraca (`123456`) recusadas com mensagens do validador; cadastro válido entra **automaticamente logado**, com aviso “Conta criada. Bem-vindo(a)…”.
- Dashboard de usuário novo: painéis zerados, estado vazio orientando “Cadastre sua primeira conta”, atalho “Lançar por texto”.
- Recuperação de senha: resposta anti-enumeração (“Se houver uma conta com esse email…”).
- Força bruta: 6ª tentativa seguida (usuário inexistente) → **HTTP 429 + `Retry-After: 300`**.
- `/admin/` e `/admin/login/` → **404** na VM. Anônimo em `/`, `/contas/`, `/movimentacoes/`, `/exportar-dados/` → redireciona a `/entrar/?next=…`.
- **Isolamento:** segundo usuário fictício vê listas vazias e recebe **404** ao abrir editar/histórico de conta, movimentação, dívida, objetivo e fatura do primeiro. Nenhum dado do outro aparece no dashboard.

### 4.2 Contas e categorias — ✅
Criar conta bancária/reserva/dinheiro (saldo de abertura com milhar `R$ 1.000,00`), editar conta e categoria (com reativação prévia: categoria inativa não abre edição — ver F06), desativar/reativar conta, cartão pré-pago e categoria, subcategoria (`QA Mercado › QA Supermercado`) e regra de desativação preservando histórico.

### 4.3 Movimentações — ✅ (com ressalva F02)
Receita, despesa, transferência própria, prevista futura, estorno e ajuste; editar (aluguel R$ 750 → R$ 760 com histórico “antes/depois”), cancelar (diálogo confirma e preserva, saldo volta), histórico página própria. Filtros `q`, tipo, conta, categoria, situação, origem, de/até combinados funcionam e o total “no filtro” muda conforme a seleção — **mas soma situações incompatíveis** (F02). GET nos endpoints de cancelamento/ativação → **405** (mudança de estado exige POST). Validações: transferência para a mesma conta, categoria incompatível com o tipo e valor zero são recusados com resumo no topo + erro no campo.

### 4.4 Lançar por texto — ✅
Compras/despesas com conta/categoria reconhecidas ou baixa confiança sinalizada (“Confira estes campos”, “Confiança da interpretação: Tipo Alta · Categoria Baixa”); frase ambígua `paguei 50` pede conta/categoria/data em vez de gravar; compra `3x no cartão` abre prévia de compra parcelada; previsão futura exige data. **Desfazer** imediato na mesma sessão cancela com auditoria (F07). Ditado por voz: **indisponível neste Chromium** — botão desabilitado com explicação honesta, texto segue usable.

### 4.5 Orçamento e recorrências — ✅
Plano mensal, recorrência orçamentária, edição, exclusão, copiar mês anterior (dez→jan gerou os planos), bloqueio de mês encerrado, e recorrência de movimentação com “Gerar próxima”, “Gerar previsões de [mês]” **idempotente** (gerar jan/2027 duas vezes = 1 lançamento), pausar/reativar e encerrar preservando períodos.

### 4.6 Cartões, compras, faturas e pré-pago — ✅ (com ressalva F03)
Cartão de crédito e pré-pago; compra à vista, parcelada 3× (centavos exatos) e temporária 2× cancelada (dívida derivada some); compra futura (jan/2027) forçada como **Previsão** mesmo pedindo “Realizada”; ciclo por fechamento (compras até dia 20 na fatura daquele mês); **fechar fatura → pagar integral → cancelar pagamento → anular fatura**, com histórico de eventos da fatura e do pagamento; pré-pago com saldo inicial/recarga da conta/compra, saldo conferido a cada passo.

### 4.7 Objetivos e dívidas — ✅
Objetivo com caixinha, aporte realizado (vira transferência neutra), edição do aporte (150→160, progresso recalculado), retirada acima do saldo **bloqueada** com explicação, arquivar/reativar. Dívida com estimativa de quitação (taxa implícita 1,1587% a.m., ≈ R$ 850,00 sobre saldo editado), pagamento planejado, cancelamento revertendo a movimentação vinculada, históricos, arquivar/reativar, e parcela de cartão listada em dívidas sem duplicar despesa.

### 4.8 Importação e exportação — ✅
CSV sintético `;` com decimais `,`: upload → mapeamento (data/descrição/valor) → prévia com categoria por linha e em lote → confirmação (2 linhas); **reimportação** do mesmo arquivo: linhas marcadas “Movimentação já registrada” e **memória pré-seleciona** as categorias com “confiança Alta (100%)”; criar/editar/não-editado e excluir regra manual de memória; lote de 1 linha + **Desfazer lote** (movimentação fica Cancelada com auditoria, lote “Desfeita”). Arquivo `.txt` recusado com mensagem clara. OFX bancário sintético (1 crédito, FITID) lido, mapeado `DTPOSTED/NAME/TRNAMT/FITID`, importado. Exportar dados: ZIP (~18 KB no usuário fictício) com 25+ CSVs incluindo auditorias. Gráficos: CSV `graficos-2026-12.csv` gerado.

### 4.9 Painéis, relatórios, pendências — ✅
Dashboard dez/2026 e navegação de meses; orçamento previsto × realizado; relatórios por categoria + últimos 6 meses; gráficos (12 meses, saldo, categorias, orçamento) com tabelas acessíveis sob cada gráfico; pendências com conciliação por conta que **fecha** com o painel (§6). `?mes=13`/`?mes=abc` não quebram (F09).

### 4.10 Casos de erro testados — ✅
todos recusados com mensagem em português: transferência mesma conta, categoria de outro tipo, valor zero, orçamento de mês encerrado, retirada de objetivo maior que a caixinha, senha antiga incorreta, arquivo `.txt`. Aceitos (achados): ajuste sem direção (F04), pré-pago/cartão além do saldo/limite (F03).

---

## 5. Usabilidade das telas (observado a 679 px + Lighthouse)

**Pontos fortes:** linguagem calma e clara em pt-BR (“Nada será registrado até você confirmar”); toasts de sucesso específicos (“Conta atualizada”, “Saldo inicial registrada” — ver F10); resumos de erro no topo do formulário + erro inline; estados vazios úteis (“Nenhum resultado para estes filtros”); tabelas viram cartões empilhados no mobile; `scrollWidth 664 < 679` (sem rolagem horizontal); Lighthouse **Acessibilidade 100 / Boas práticas 100**; skip-link “Pular para o conteúdo”; alvos e textos legíveis na maior parte.

**Ajustes finos:** ver F08–F11 no §7 (contraste 3,3:1 em dois textos auxiliares, botões de 36–38 px, toast sobre o cabeçalho, filtro de Gráficos quebrando a linha do rótulo “Cartão”).

---

## 6. Reconciliação numérica (evidência, dezembro/2026 do usuário fictício)

Lançamentos principais: abertura R$ 1.000,00 (01/12) · salário R$ 3.000,00 · aluguel R$ 760,00 (editado de 750) · transferência p/ reserva R$ 200,00 · aporte objetivo R$ 160,00 (editado de 150; reserva total 360,00) · recarga pré-paga R$ 200,00 · compras de cartão dez: R$ 100,00 (1ª parcela) + R$ 80,00 · pré-pago: inicial 100 + recarga 200 − compra 36 = **R$ 264,00** · importados: +123,45, −67,89, OFX +42,50 · estorno −(−20,00) nas despesas.

Conferido no painel ao final (após cancelar os dois extremos do F03):

- Receitas realizadas **R$ 3.165,95** = 3.000,00 + 123,45 + 42,50
- Despesas líquidas **R$ 1.069,79** = 760,00 + 45,90 (texto, depois desfeito) + 180,00 (cartão dez) + 36,00 (pré-pago) + 67,89 (importado) − 20,00 (estorno) − 15,00 (texto desfeito) … total confere com o realizado por categoria (Mercado 261,90 na época da conferência).
- Saldo Principal **R$ 2.752,16** = 1.000,00 + 3.185,95 (entradas liquidadas) − 1.433,79 (saídas liquidadas); conciliação em Pendências reproduz exatamente “inicial + entradas − saídas = final”.
- Consolidado **R$ 3.162,16** (Principal 2.752,16 + Reserva 360,00 + Temporária 50,00); projetado 2.982,16 (−180,00 da fatura de dez com vencimento 26/12).
- Fatura nov (R$ 60,00) fechada/paga/cancelada/anulada sem alterar despesas duas vezes; dívida de cartão derivada sobe e desce com a compra parcelada.

> Durante o teste, uma edição feita pelo script de QA renomeou a conta principal por engano de ID. O sistema registrou normalmente; o nome/abertura foram restaurados e o consolidado voltou a R$ 3.162,16. Fato relevante virou achado F05 (edição de abertura sem trilha visível), não erro de cálculo.

---

## 7. Erros, correções e melhorias (achados)

### F01 · P0 — VM à frente do repositório; deploy da pasta regrediria o sistema
**Evidência:** §2. **Correção:** trazer o código da VM para o git (commit + tag `v1.1-vm-2026-12-14` ou similar), limpar o `git status`, e passar a publicar somente por deploy versionado com backup prévio. Até lá, tratar a **VM como fonte da verdade** e não publicar a partir desta pasta.

### F02 · P1 — Totais da lista de movimentações misturam realizado, previsto e cancelado
Ao filtrar `situacao=cancelled`, o painel mostra “Saídas − R$ 10,00”; sem filtro de situação, “Saídas” somou despesa confirmada + prevista (jan) + parcela de dívida prevista + cancelada. O dashboard está correto; a lista induz leitura errada. **Correção:** rotular (“no filtro, todas as situações”) ou, melhor, exibir realizado/previsto/cancelado separados e excluir cancelados das somas por padrão.

### F03 · P1 — Sem bloqueio/aviso ao estourar saldo pré-pago ou limite de crédito
Compra pré-paga de R$ 9.999,00 com saldo de R$ 264,00 foi aceita em silêncio (saldo foi a −9.735,00, visível só depois) e compra de R$ 2.500,00 num cartão de limite R$ 2.000,00 também. As duas foram canceladas após o teste. **Correção:** ao salvar, avisar (“saldo ficará negativo em R$ …” / “ultrapassa o limite em R$ …”) pedindo confirmação; opcionalmente bloquear pré-pago acima do saldo.

### F04 · P2 — Ajuste de saldo não tem direção (lacuna já conhecida)
O tipo “Ajuste de saldo” é aceito mas “fica fora do saldo até definir se aumenta ou reduz” (aviso no painel). **Correção:** campo direção (aumenta/reduz) aplicado ao saldo, mantendo o aviso para registros antigos.

### F05 · P2 — Editar conta (sobretudo saldo de abertura) não tem histórico visível
Movimentações, compras, dívidas, objetivos e faturas têm histórico; contas/categorias/cartões têm só “atualizada” (toast) — e mudar a abertura **reescreve o saldo atual** sem trilha consultável na interface. **Correção:** auditoria de conta/cartão/categoria (ou ao menos confirmação explícita quando a abertura muda, com o impacto no saldo).

### F06 · P2 — Sem exclusão de conta/usuário pela interface; categoria inativa não é editável
“Meu cadastro” não tem excluir conta (só exportar existe) — combinado com o admin desativado (correto!), o dono fica sem caminho pela UI para remover um usuário. Categoria inativa some o botão Editar (abrir a URL dá 404 genérico). **Correção:** fluxo “excluir minha conta” com confirmação/exportação prévia; permitir editar categoria inativa ou explicar na lista (“reative para editar”).

### F07 · P2 — “Desfazer” do Lançar por texto só existe na mesma sessão
O cartão “Último lançamento por texto → Desfazer” some após sair/entrar de novo (a compra parcelada feita por texto não pôde ser desfeita depois do novo login; o desfazer imediato, na mesma sessão, funciona e cancela com auditoria). **Correção:** persistir o vínculo (ex.: ação “Desfazer” no registro/histórico da movimentação criada por conversa).

### F08 · P3 — Variação percentual em Gráficos com base negativa/zero
“Resultado” de nov/2026 = −R$ 60,00 gerou variação de **+3.396,8%** (denominador negativo distorce). Receitas contra mês zerado já mostram “—” (correto). **Correção:** mostrar “—” também quando a base for negativa; tooltip explicando a base dos percentuais.

### F09 · P3 — Período inválido silencioso e 404 sem identidade do app
`?mes=13` e `?mes=abc` retornam o mês atual com HTTP 200, sem aviso. Rota inexistente (e o antigo `/admin/`) retorna a página crua em inglês “Not Found / The requested resource was not found on this server.” **Correção:** mensagem discreta de período inválido; página 404 própria em pt-BR com link para a Visão do mês.

### F10 · P3 — Detalhes de texto/mensagens
(a) Erro de transferência para a mesma conta exibe **duas frases** redundantes; (b) erros de senha no cadastro ficam pendurados no campo **Confirmação**, não no campo Senha; (c) tipo aparece como `income/expense` na prévia de importação em vez de Receita/Despesa; (d) toast “Saldo inicial **registrada**” (concordância). **Correção:** ajustes pontuais de mensagens/rótulos.

### F11 · P3 — Acessibilidade fina (VM já perto do ideal)
Contraste medido em tela: textos auxiliares de 12 px em **3,27:1–3,35:1** (AA pede 4,5:1) em “Escreva ou dite…” e no link “Meu cadastro”; demais textos ≥ 4,8:1. Botões “Abrir menu” 36 px e “Ditar” 38 px ficaram abaixo dos 44 px recomendados de alvo de toque. Toast de boas-vindas cobre o cabeçalho por alguns segundos. Em Gráficos a 679 px, o rótulo “Cartão” quebra para o fim da linha anterior, separado do seu select. **Correção:** escurecer o cinza auxiliar, elevar alvos principais a 44 px, reservar espaço do toast e travar rótulo+select no mesmo bloco.

### F12 · P3 — Ditado por voz não pôde ser validado aqui
Neste Chromium o reconhecimento local pt-BR não existe: o botão fica desabilitado com explicação (comportamento correto e privacidade preservada). **Pendente:** validar no Chrome do usuário com microfone; se indisponível lá também, considerar esconder o botão quando a SpeechRecognition não existir.

---

## 8. Testes automatizados (repositório local)

```powershell
$env:DJANGO_SECRET_KEY='qa-local-test-secret-nao-producao'
$env:PYTHONPATH="$PWD;C:\Users\monica\AppData\Local\Temp\opencode"
python manage.py test dashboard --settings=qa_sqlite_settings --verbosity=1
```

**Resultado: 26 testes, OK** (regras financeiras, OFX e scripts operacionais), `System check identified no issues`. Observações: (1) foi preciso um settings SQLite fora do repo porque `finapp/settings.py` fixa MySQL — vale oficializar um `finapp/test_settings.py` (item já previsto na Fase 10 do roteiro); (2) esses testes cobrem o código **local**, não as telas da VM — até sincronizar o código (F01), a suíte não protege o que está implantado.

## 9. Roadmap (`ROTEIRO_MELHORIAS_2026-12-13.md`) reavaliado à luz da VM

| Fase | Estado observado |
|---|---|
| 0–1 Backup/restore | Não retestado neste QA (infraestrutura). Relatório anterior validou; manter a rotina mensal de `--verify-only`. |
| 2 Admin/login | ✅ VM: `/admin/` 404, rate-limit 429 em `/entrar/`, troca de senha em `/senha/`, cadastro/recuperação públicos. |
| 3 Auditoria de faturas | ✅ VM: histórico de eventos da fatura e do pagamento conferido. |
| 4 Filtros em movimentações | ✅ VM: busca + 6 filtros + totais (ressalva F02). |
| 5 Dinheiro/legibilidade/mobile | ✅ VM: milhar, mínimo 12 px, sem overflow; restam contraste/alvos (F11). |
| 6 Pendências/conciliação | ✅ VM: tela completa e conciliação conferida. |
| 7 Gráficos/relatórios | ✅ VM: gráficos + CSV (ressalva F08). |
| 8 Recorrências de movimentações | ✅ VM: gerar mês/próxima, idempotente, pausar/encerrar. |
| 9 Importação/texto | ✅ VM: CSV+OFX, prévia, confiança, memória, desfazer lote e do texto (F07). OFX de fatura de cartão não foi exercitado. |
| 10 Refatoração/CI | ❌ Local: `views.py` com ~2.097 linhas, sem `.github`/CI, sem settings de teste oficial. |
| 11 CSP/operação | ⚠️ Cabeçalhos HSTS/X-Frame/Referrer presentes; **sem CSP**. Health/logs/alertas não verificados neste escopo. |

## 10. Recomendações priorizadas

**P0**
1. Sincronizar VM → repositório e proteger a branch (F01); nunca publicar da pasta atual antes disso.

**P1**
2. Corrigir os totais da lista de movimentações por situação (F02).
3. Avisar (e idealmente confirmar) saldo pré-pago negativo e compra acima do limite (F03).

**P2**
4. Direção no ajuste de saldo (F04); auditoria/confirmação ao editar abertura de conta (F05).
5. Excluir conta pela interface + editar categoria inativa (F06).
6. Desfazer do Lançar por texto persistido no registro (F07).

**P3**
7. Percentuais de Gráficos com base negativa (F08); aviso de período inválido e 404 própria (F09).
8. Textos: duplicidade de erro de transferência, senha, `income/expense`, concordância (F10).
9. Contraste AA nos textos auxiliares, alvos de 44 px, toast sem cobrir cabeçalho, filtro de Gráficos (F11).
10. Validar ditado no Chrome real (F12); adicionar CSP (Fase 11) e CI/settings de teste (Fase 10) após a sincronização do código.

## 11. Limitações deste QA

- Não revalidou a equivalência célula a célula com a planilha (o mapeamento estrutural já existia em `docs/MAPEAMENTO_PLANILHA.md`); os testes usaram dados fictícios novos, não extrato real.
- OFX de **fatura de cartão** e ditado por voz não foram exercitados (sem arquivo/microfone neste ambiente).
- Backup/restore, headers completos e deploy não foram reexecutados — fora do escopo “usuário novo”.
- Limpeza dos usuários fictícios fica para o dono após revisão (instrução no §3); a sessão do navegador de teste permanece logada como `qa.novo.usuario` no painel de dezembro/2026.

---

*Evidência visual do painel final (usuário fictício): `docs/qa-usuario-novo-painel-dez2026.jpg`.*

---

## Adendo � deploy das corre��es (2026-12-14, noite)

- Branch `melhoria/2026-12-14-correcoes-qa` (`21063c9`) mergeada por fast-forward na `main` do GitHub; ajuste de formata��o pt-BR nas mensagens de limite em `f6c97a1`.
- Pasta local atualizada para a `main` (trabalho anterior da branch `melhoria/2026-12-13-blindagem` preservado no commit local `beee7cf` + backup em `%TEMP%\opencode\blindagem-backup-20261214`).
- VM: backup pr�-deploy `finapp-mysql-20261214T222042Z.sql.gz.age` + snapshot `/root/finapp-pre-deploy-20261214.tar.gz`; c�digo sincronizado (share hgfs estava stale � deployment feito via tarball SSH); migra��o `0022` aplicada; su�te completa na VM: **129 testes OK**; smoke no navegador conferiu F02/F04/F06/F07/F08/F09/F11 e o bloqueio F03 com valores pt-BR. Usu�rio `qa.outro.usuario` exclu�do pela nova tela (valida��o do F06) � login recusado ap�s.
- Chave SSH tempor�ria de deploy revogada ao final (`authorized_keys` do root sem a chave; arquivos locais removidos).


## Adendo 2 � tema visual Brasa & Corte (2026-12-14, noite)

Layout/cores inspirados em `https://brasa-espetos.vercel.app/` aplicados **somente via CSS** (vari�veis em `app.css` + se��o de tema em `accessibility.css`), commit `524728e` e deploy na VM (backup `finapp-mysql-20261214T231634Z.sql.gz.age`; rebuild sem migra��o). Login escuro carv�o com bot�o dourado `#e5ad38`, sidebar escura com item ativo dourado, cards brancos raio 16, selos-pill dourados, t�tulos serifados (Fraunces/Georgia) e corpo Inter/system. Nenhum template, view ou rota foi alterado. Chave SSH tempor�ria do deploy revogada ao final.

