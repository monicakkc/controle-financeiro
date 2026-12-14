# Avaliação de usabilidade e proposta de menu — 2026-12-14

**Escopo:** somente leitura/avaliação (nenhum código alterado). Base: inspeção do `sidebar.html` atual, telas conferidas no QA de usuário novo (12–14/12), tema visual “Brasa & Corte” já aplicado e testes de uso em telas pequenas (679 px, sem overflow horizontal; Lighthouse Acessibilidade 100).

## 1. Diagnóstico do menu atual

O menu lateral tem **22 links**, dos quais **15 estão sob o rótulo único “ORGANIZAR”**:

- Visão do mês
- ORGANIZAR: Lançar por texto, Movimentações, Recorrências (sublink), Pendências, Orçamento, Contas, Cartões, Compras do cartão (sublink), Faturas (sublink), Cartões pré-pagos (sublink), Categorias, Importar extrato, Objetivos, Dívidas
- ACOMPANHAR: Relatórios, Gráficos (sublink)
- DADOS: Exportar dados
- Rodapé: Meu cadastro, Alterar senha, Sair da conta

Problemas objetivos:

1. **“ORGANIZAR” virou gaveta de tudo.** Agrupar ajuda quando o grupo é homogêneo; aqui mistura tarefas diárias (Movimentações), cadastros raros (Categorias), planejamento (Orçamento/Objetivos/Dívidas) e alertas (Pendências). O usuário precisa reler a lista inteira a cada navegação.
2. **Hierarquia invertida em Cartões.** O item “Cartões” leva ao *cadastro* de cartões; as tarefas diárias (Compras, Faturas, Pré-pagos) são sublinks abaixo. Quem quer “ver a fatura” clica primeiro no lugar errado.
3. **Duas “Recorrências” homônimas.** “Recorrências” no menu = lançamentos recorrentes (salário/aluguel); existe ainda a recorrência *orçamentária* dentro de Orçamento. Mesmo nome, conceitos diferentes — fonte clássica de clique errado e de dúvida (“qual é a minha?”).
4. **Redundâncias.** “Alterar senha” ocupa vaga no menu, mas já é um link dentro de “Meu cadastro”. “Lançar por texto” é apenas uma âncora para o painel do dashboard — ocupa um item inteiro de menu para rolar a página.
5. **Frequência ignorada.** Pendências (alerta diário com badge) tem o mesmo peso visual de Categorias (cadastro raro). Exportar dados (raríssimo) tem grupo próprio (“DADOS”) com 1 item.
6. **Desktop ok, mobile arrastado.** No celular o menu vira gaveta aberta pelo ☰; tarefas de 10 segundos (ver pendência, lançar despesa) exigem abrir a gaveta e rolar 22 itens.

O que está certo e deve ser mantido: ícones por item, `aria-current` no item ativo, badge de pendências, sublinks recolhíveis já existentes (Recorrências, Compras/Faturas/Pré-pagos, Gráficos) — a proposta abaixo só estende esse padrão em vez de inventar outro.

## 2. Proposta de menu (Opção A — recomendada: enxuto com grupos recolhíveis)

Sem mudar nenhuma URL, view ou fluxo — só reorganizar `templates/partials/sidebar.html` (+ CSS de grupo). De 22 links visíveis para **7 itens + 1 CTA**:

```
[f finanças pessoais]

[ + Lançar ]                          ← CTA dourado fixo (vai para Lançar por texto)
◷ Visão do mês                       ● pendências (badge) — sai o item Pendências daqui? ver nota

▾ Movimentações
    Lançamentos
    Lançamentos recorrentes           (hoje: “Recorrências”)
    Importar extrato

▾ Cartões
    Compras do cartão
    Faturas
    Pré-pagos

▸ Planejamento                        (grupo recolhível; abre sozinho na página atual)
    Orçamento
    Orçamento recorrente              (hoje dentro de Orçamento; desambigua o nome)
    Objetivos
    Dívidas

▸ Acompanhar
    Pendências                        (mantém badge com contagem)
    Relatórios
    Gráficos

▸ Cadastros e dados
    Contas
    Categorias
    Exportar dados

Seus dados ficam privados
Meu cadastro · Sair da conta          (Alterar senha sai do menu — já existe dentro de Meu cadastro)
```

Decisões embutidas:

- **CTA “+ Lançar”** no topo (padrão do botão dourado do site de referência): a ação mais frequente vira um botão, não um item de lista. Destino: o mesmo de hoje (`dashboard#lancar-por-texto`) — ou, melhor, a página `/conversa/`; manter a âncora evita qualquer mudança de fluxo.
- **Pendências continua item próprio** dentro de “Acompanhar” com badge (é alerta, não cadastro). Alternativa descartada: embutir a contagem só no “Visão do mês” economizaria 1 item, mas esconderia o destino do alerta.
- **Grupos com `<details>`/acordeão simples**: grupo da página atual nasce aberto (mesmo padrão dos sublinks de hoje); no mobile vale o mesmo dentro da gaveta.
- **Renomear para desambiguar**: “Recorrências” (lançamentos) → **“Lançamentos recorrentes”**; recorrência orçamentária → **“Orçamento recorrente”**; sublink “Cartões pré-pagos” → **“Pré-pagos”** (o grupo já diz Cartões).
- **Hub Cartões**: o título do grupo não é link (ou, se for, aponta para Compras do cartão — a tarefa principal — e o cadastro continua acessível a partir de lá). Isso corrige a hierarquia invertida sem criar página nova.

**Opção B (mínima, se preferir não recolher grupos):** manter tudo visível, mas trocar os rótulos atuais por grupos de verdade — `DINHEIRO` (Movimentações, Pendências), `PLANEJAR` (Orçamento, Objetivos, Dívidas), `CARTÕES` (Compras, Faturas, Pré-pagos, Cadastro de cartões), `CADASTROS` (Contas, Categorias), `ANÁLISE` (Relatórios, Gráficos, Exportar) — e aplicar as renomeações/remoções de redundância acima. Corta a poluição sem esconder nada; perde o ganho de escaneabilidade da Opção A.

## 3. Telas — melhorias de usabilidade (priorizadas)

### Painel (Visão do mês)
1. **A caixa “Lançar por texto” é a primeira coisa da tela** e empurra os números para baixo (no mobile, os KPIs só aparecem após rolar). Sugestão: caixa recolhida por padrão (“Toque para lançar por texto…”) ou um campo único de uma linha que expande ao digitar; os KPIs voltam ao topo. Manter o cartão “Último lançamento → Desfazer” logo abaixo das ações, não no topo.
2. **Hierarquia dos 6 cartões-resumo:** hoje Receitas/Despesas/Resultado/Saldo atual/Saldo projetado/Pendências têm o mesmo peso. Sugestão: destacar **Resultado do mês** e **Saldo projetado** (são os números de decisão); transformar Pendências em faixa de alerta (aparece só quando > 0, com botão “Ver pendências”) em vez de cartão permanente.
3. **“Itens considerados no saldo do período”** é linguagem de sistema. Renomear para algo humano (“O que entra/sai até 31/12”) e recolher em `<details>` no mobile — o conteúdo continua a um toque.
4. Manter como está: aviso de saldo projetado negativo, seletor de mês/ano, atalhos “Nova movimentação / Compra de cartão” (esses dois podem fundir-se no CTA “+ Lançar” do menu).

### Movimentações
5. Os 4 cartões de totais ocupam uma tela inteira no celular antes da lista. Sugestão: virar **faixa única compacta** no mobile (“3 lançamentos · Entradas R$ … · Saídas R$ …”), mantendo os cartões no desktop.
6. Ações da linha (Histórico/Editar/Cancelar) são links de texto pequenos;primary action poderia ser um botão discreto “Editar” e o resto em menu “⋯” — opcional, ganho pequeno frente ao risco de esconder o Cancelar.

### Formulários (ganho grande, risco baixo)
7. **Campos condicionais sempre visíveis:** o formulário de movimentação mostra os 11 campos de uma vez — “Conta de destino” e “Direção do ajuste” aparecem mesmo para receita comum; no pré-pago, conta/categoria aparecem para todo tipo de operação. Sugestão: mostrar/esconder por tipo com um script simples (o sistema já usa esse padrão no ditado por voz), sem tocar nas views.
8. **Progressive disclosure dos campos avançados:** deixar visíveis descrição, valor, tipo, conta, categoria e data; “Vencimento” e “Data de liquidação” (e, nas dívidas, os campos de cotação/quitação) dentro de um `<details>` “Mais detalhes”. Reduz medo do formulário novo.
9. **Rótulos de data:** “Data de competência” é jargão contábil; trocar o rótulo visível para **“Data”** com ajuda “Conta no mês desta data”, mantendo o nome técnico só no `help_text` se necessário.

### Importação (wizard)
10. Falta **indicador de etapas** (1 Arquivo → 2 Mapear colunas → 3 Revisar e confirmar) no topo das três telas — hoje o usuário só percebe pelo título. É só visual (3 pills, etapa atual dourada, como os chips do site de referência).

### Faturas
11. A lista mistura projetadas/abertas/pagas numa tabela só. Sugestão: **chips de filtro por situação** no topo (Todas · Em aberto · Pagas · Anuladas), reusando o visual dos filtros de período já existente — sem nova rota.

### Navegação mobile
12. **Barra inferior de navegação** no celular (Início · Movimentações · ＋ Lançar (círculo dourado) · Cartões · Mais), mantendo a gaveta completa no “Mais”. Tarefas de 10 segundos a um toque, sem abrir o menu. É a mudança de maior impacto no uso em tela pequena; continua sendo só template+CSS.
13. No desktop, um atalho de **busca** na topbar (“Buscar lançamento…”) apontando para `/movimentacoes/?q=…` encurta o caminho mais comum depois do lançamento.

### O que NÃO mexer
- URLs, nomes de campos e fluxo de confirmação (prévia do texto, prévia da importação) estão claros e seguros — não há ganho em alterá-los.
- Estados vazios, mensagens de erro com resumo no topo + erro no campo, e avisos de saldo: já estão no ponto; só não regredir.
- Acessibilidade atual (skip-link, foco visível dourado, alvos de 44px, Lighthouse 100): qualquer item acima deve preservar esses padrões.

## 4. Ordem sugerida de implementação

| Ordem | Mudança | Esforço | Risco |
|---|---|---|---|
| 1 | Menu Opção A (só `sidebar.html` + CSS de grupos/CTA) + renomeações | Baixo | Baixo — URLs intactas; testes de templates cobrem |
| 2 | Painel: caixa de texto recolhível + faixa de pendências (trocar ordem/visibilidade) | Baixo | Baixo |
| 3 | Campos condicionais nos formulários de movimentação e pré-pago (JS simples) | Médio | Baixo — mesmo POST, mesmos campos |
| 4 | Barra inferior mobile + busca na topbar | Médio | Baixo — navegação adicional, gaveta continua |
| 5 | Stepper da importação e chips de situação em Faturas | Médio | Baixo |

Com isso o menu visível cai de 22 para ~8 itens, o caminho “quero lançar / ver pendência / conferir fatura” encurta de 2–3 cliques para 1, e nenhuma tela muda de endereço ou de comportamento.
