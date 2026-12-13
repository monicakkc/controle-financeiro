# QA geral da aplicação — 12/12/2026

## Escopo e segurança da rodada

- Revisão somente de leitura. Nenhum formulário foi enviado, lançamento criado, editado, cancelado ou arquivado.
- Percorridas as telas principais e 141 links internos para páginas de consulta, edição, histórico e formulários vazios.
- Conferidos títulos, cabeçalhos e largura do documento no navegador disponível (viewport de 693 px).
- Os registros de teste existentes, inclusive arquivados/cancelados, foram preservados.

## Achados priorizados

### QA-01 — Rolagem horizontal na tela Cartões em largura intermediária

**Prioridade:** P2 — usabilidade/responsividade  
**Tela:** `/cartoes/`  
**Reprodução:** abrir Cartões em viewport de 693 px.  
**Atual:** documento com 756 px para viewport de 693 px; a faixa de ações e o botão “Novo cartão” ultrapassam a borda direita em 63 px.  
**Esperado:** menu, conteúdo e ações devem se ajustar sem rolagem horizontal global.

**Hipótese técnica:** o menu lateral só muda para o modo móvel até 680 px. Entre 681 e 1.100 px, a barra lateral fixa ainda ocupa 220 px, enquanto os controles da página Cartões continuam em linha. O `budget-actions` tem 491 px dentro de uma área principal de 459 px.

**Roteiro de correção:** alinhar o breakpoint do menu/conteúdo com o das tabelas ou permitir que os controles da tela Cartões quebrem linha. Revalidar a visão do mês, Cartões e Movimentações em 360, 390, 681, 693, 768, 900, 1.024 e 1.280 px; em todos, confirmar `document.scrollWidth <= viewport`.

### QA-02 — Ações genéricas para movimentações gerenciadas por Dívidas/Objetivos

**Prioridade:** P2 — fluxo enganoso, com proteção de dados no servidor  
**Tela:** `/movimentacoes/`  
**Reprodução:** abrir “Editar” em uma movimentação criada por pagamento de dívida. A rota retorna à lista de Dívidas com mensagem orientando a editar o pagamento por lá. O cancelamento segue guarda equivalente no servidor e não deve alterar essa movimentação diretamente.

**Atual:** a tabela oferece “Editar” e “Cancelar” para toda movimentação não cancelada, inclusive para registros geridos por pagamentos de dívida e aportes/retiradas de objetivos. O servidor barra a alteração direta, mas a ação visível não leva ao fluxo correto.

**Esperado:** mostrar somente o histórico nessa linha ou encaminhar a pessoa diretamente à edição do pagamento/aporte que controla o registro. As proteções do servidor devem permanecer.

**Roteiro de correção:** identificar no contexto/template as movimentações vinculadas a `DebtPayment` e `GoalContribution`; ajustar as ações; testar edição/cancelamento pelo fluxo de origem e confirmar uma única movimentação vinculada e histórico íntegro.

### QA-03 — Falta de testes automatizados para as regras financeiras centrais

**Prioridade:** P1 — prevenção de regressões financeiras  
**Atual:** a suíte automatizada disponível nesta cópia tem três testes do leitor OFX/QFX. As regras financeiras já percorridas manualmente não têm cobertura automatizada equivalente.

**Roteiro de melhoria:** criar testes Django de regressão, sem depender de dados reais, para: saldo e projeção por situação/data; transferência que não entra como receita/despesa; orçamento e recorrências; compra parcelada, fatura e pagamento sem duplicidade; pagamentos de dívida e aportes com cancelamento/auditoria; importação com duplicidade e memória de categoria; isolamento entre usuários e exigência de POST nas ações mutáveis.

## Resultado das verificações

- Três testes existentes de OFX/QFX: **passaram**.
- Sintaxe dos 37 arquivos Python verificados por AST após as correções: **passou**.
- Sintaxe de `static/js/conversation_voice.js` com Node: **passou**.
- Páginas principais e formulários vazios abriram com título e cabeçalho esperados. A maioria não apresentou largura de documento acima do viewport observado.
- `python manage.py check` e a nova suíte Django: **não executáveis no Windows desta estação**, porque o ambiente local não tem Django instalado (`ModuleNotFoundError`). A suíte agora contém 11 novos testes, mas precisa ser executada dentro da VM/contêiner antes de considerar a validação encerrada.
- Exportação: não repetida nesta navegação; o endpoint entrega um arquivo de dados e o navegador bloqueou a tentativa de abri-lo como página. A exportação já havia sido conferida em uma validação anterior.
- Ditado por voz: não revalidado nesta rodada; depende do reconhecimento de fala disponível no navegador/dispositivo.

## Correções aplicadas no código após a rodada

- **QA-01:** o breakpoint do menu e dos ajustes móveis foi alinhado em 900 px nas folhas `app.css`, `forms.css` e `history.css`. O modo móvel passa a ser ativado antes da faixa de largura que apresentou o excesso lateral.
- **QA-02:** a tabela de movimentações agora distingue movimentos vinculados a pagamentos de dívidas e a contribuições de objetivos. Ela encaminha edição e cancelamento ao registro de origem e carrega essas relações junto com a lista; movimentos independentes continuam usando suas próprias ações.
- **QA-03:** adicionados 11 testes Django de regressão em `dashboard/tests/test_financial_rules.py` para projeção/saldos, orçamento/recorrência, parcelamento e fatura paga, cartão pré-pago, memória e duplicidade CSV, isolamento e POST, pagamento de dívida, objetivo/transferência e estimativa de quitação.

Essas alterações estão no workspace e ainda precisam ser publicadas na VM. O navegador e o `manage.py check` ainda precisam ser revalidados no ambiente Django depois da publicação.

## Ordem sugerida para a próxima rodada

1. Publicar na VM, executar `python manage.py check` e a suíte `python manage.py test dashboard.tests`.
2. Repetir a matriz de larguras para confirmar QA-01 em todas as telas principais.
3. Conferir na interface os novos links de QA-02 e verificar que pagamento/aporte continuam alterando uma única movimentação.
4. Quando houver arquivo apropriado, validar OFX/QFX real; testar exportação e voz em seus ambientes compatíveis.
