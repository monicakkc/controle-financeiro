# Mapeamento inicial da planilha de referência

**Estado:** inventário estrutural e de fórmulas; validação semântica ainda pendente.  
**Fonte:** `Planejamento_Financeiro_2027 - proposta aprimorada.xlsx`.  
**Privacidade:** este documento não reproduz lançamentos, saldos, nomes de contas/cartões, nem fórmulas completas.

## Abas e complexidade observada

| Aba | Fórmulas | Padrões de cálculo encontrados | Leitura para o aplicativo |
|---|---:|---|---|
| Orçamento | 1.029 | Agregações, condições, buscas e muitas referências a outras abas; aparecem funções como `QUERY`, `FILTER`, `LET`, `INDEX` e `MATCH` no arquivo exportado. | Planejamento por período e cálculos derivados. Reproduzir regras no modelo do app, não copiar fórmulas de planilha. |
| acompanhamento | 91 | Somas e aritmética com referências a outras abas, distribuídas em colunas de período. | Comparação resumida do orçamento e do realizado. |
| Análise | 55 | Condições, somas e diferenças; referências a outras abas. | Indicadores e comparativos dependentes das áreas-base. |
| Fluxo Caixa | 7.728 | Datas, aritmética e buscas; 3.288 fórmulas de matriz e 3.296 fórmulas com referências entre abas. | Projeção/consolidação com dependências entre períodos e cadastros. Exige conferir ordem temporal e convenção de saldo. |
| Cartões | 2.652 | Buscas e somas; 2.571 fórmulas de matriz e referências entre abas. | Área com regras de cartão e obrigações futuras; requer mapear ciclo, parcelas e liquidação da fatura. |
| Dívidas | 76 | Condições e funções financeiras/de data, incluindo `PV`, `RATE` e `EDATE`. | Há cálculo de financiamento/amortização além de uma lista simples de parcelas; método e premissas precisam ser confirmados. |
| Objetivos | 4 | Somas e aritmética básica. | Progresso no app usa uma conta de caixinha e transferências; validar saldo inicial e convenção de período com a planilha. |

Os totais de fórmulas são contagens de células com fórmula, não quantidade de regras únicas. As mesmas regras se repetem por mês, linha ou faixa. “Referência entre abas” indica dependência de outras áreas da planilha, não identifica qualquer conta ou instituição.

## Estrutura de campos identificada

As seguintes famílias de rótulos aparecem nas áreas com cálculo. A lista descreve temas, sem transcrever nomes de categorias ou dados de contas:

- **Orçamento:** período mensal, valores, saldos, cartão e transferência; fórmulas concentradas em colunas mensais.
- **Acompanhamento:** mês, receitas, saldos e fechamento de fatura; resultados referenciam outras abas.
- **Análise:** indicadores organizados por mês, com fórmulas condicionais e comparações.
- **Fluxo Caixa:** datas, valores, saldos, cartões e limites; aparecem colunas distintas para componentes de saldo e compromissos de cartão.
- **Cartões:** grupos repetidos de campos de data e valor, compatíveis com uma estrutura por cartão/período; a regra exata de cada grupo ainda precisa ser ligada aos rótulos e às fórmulas de origem.
- **Dívidas:** dívida, parcelas, juros/taxa, datas e saldo, com funções financeiras e de calendário.
- **Objetivos:** meta, período e mês, com poucos cálculos de soma e diferença.

Essa leitura dá os eixos do esquema conceitual, mas ainda não fecha os nomes das entidades nem a semântica de cada coluna. Em especial, os grupos repetidos da aba Cartões precisam ser comparados com a definição de fechamento, vencimento e parcelas do PRD.

## Dependências entre abas

As fórmulas exportadas mostram esta rede de dependências diretas:

- **Orçamento ↔ Fluxo Caixa:** referências nos dois sentidos, portanto mudanças em qualquer regra de caixa/orçamento precisam ser verificadas juntas.
- **Orçamento ↔ Cartões:** referências nos dois sentidos; a relação entre compras, fatura e orçamento precisa de casos de conferência.
- **Fluxo Caixa → Cartões:** há referências adicionais do caixa à área de cartões.
- **Acompanhamento → Orçamento** e **Análise → Orçamento:** as duas áreas derivam indicadores do orçamento.
- **Dívidas → Orçamento:** existem referências da dívida para o orçamento.
- **Objetivos:** as poucas fórmulas encontradas não apontaram referências para outras abas.

### Regra identificada na aba Dívidas

- A taxa mensal implícita é inferida pela função financeira `RATE` a partir do valor da parcela, da quantidade de parcelas usada na cotação de quitação e do valor cotado pelo credor.
- O valor para quitar sem juros futuros é calculado como valor presente das parcelas que ainda faltam, usando a taxa mensal inferida ou informada.
- O custo para antecipar a última parcela é o valor daquela parcela descontado pelo fator `(1 + taxa mensal) ^ parcelas restantes`.
- O app agora apresenta esses resultados como estimativas; a taxa inferida tem prioridade quando a cotação e a quantidade de parcelas da cotação forem preenchidas juntas. Sem cotação, pode ser usada uma taxa mensal informada.
- O saldo devedor não é substituído por esses valores estimados: continua sendo atualizado manualmente a partir do credor.

O grafo indica dependências da planilha, mas não determina sozinho se uma referência significa previsão, realizado, saldo ou apenas apresentação. Essa semântica será confirmada ao rastrear rótulos, períodos e fórmulas por bloco.

## Regras já refletidas no desenho do app

- As sete abas correspondem às áreas de produto do PRD: orçamento, acompanhamento, análise, caixa, cartões, dívidas e objetivos.
- Orçamento, acompanhamento, análise, fluxo de caixa e cartões têm dependências cruzadas. O app deve manter dados-base explícitos e gerar os painéis a partir deles, evitando duplicar valores derivados como entradas manuais.
- Fluxo de caixa e cartões têm o maior volume de cálculo, incluindo fórmulas de matriz. Essas regras devem virar serviços de domínio e projeções explicáveis, com exemplos de referência para validação.
- A área de dívidas calcula juros/parcelas com funções financeiras; não basta guardar um saldo e dividir pelo número de meses.
- O `.xlsx` exportado contém funções e construções de fórmula vindas do Google Sheets. O comportamento da planilha deve ser validado contra resultados da fonte antes de declarar equivalência no aplicativo.

## Pendências antes do modelo financeiro completo

1. Mapear campos de entrada, intervalos mensais, cadastros e listas de validação em cada aba, sem importar dados reais para o protótipo.
2. Conferir, com exemplos, como a planilha calcula saldo inicial/final, realizado versus previsto, competência versus liquidação e transferências próprias.
3. Documentar fechamento, vencimento, parcelas, pagamentos e cartão pré-pago; verificar se pagamentos de fatura são tratados sem duplicar despesas.
4. Identificar método, taxa, periodicidade e premissas usadas pela simulação de dívidas; marcar quais dados são estimados.
5. Confirmado com a usuária: o valor reservado corresponde a uma caixinha de emergência e os aportes saem de uma conta; no app, a caixinha é representada por uma conta de reserva e os aportes/retiradas são transferências entre contas.
6. Criar casos de referência com valores fictícios e resultados esperados. O núcleo provisório de contas, categorias e movimentações já foi iniciado; fechar as demais entidades após validar os respectivos blocos.

## Núcleo de dados e painel provisório já iniciado

O primeiro esquema Django/MySQL contém:

- **Conta:** usuário proprietário, tipo (bancária, dinheiro ou pré-paga), saldo e data de abertura, moeda e estado ativo.
- **Categoria:** tipo receita/despesa e hierarquia opcional de subcategorias, sempre vinculada ao usuário.
- **Movimentação:** valor decimal positivo, tipo, estado, origem, descrição original/normalizada, data de competência, vencimento e liquidação independentes; conta, categoria, transferência entre contas e vínculo opcional a estorno.
- **Histórico de movimentações:** retrato anterior e posterior para criação, edição e cancelamento; cancelar mantém o lançamento e o marca como cancelado.
- **Painel e saldos atuais:** uma primeira regra operacional já soma saldo de abertura, liquidações e transferências; receitas/despesas do mês são agrupadas por competência. O detalhe e as decisões provisórias constam em `REGRAS_SALDOS_E_PAINEL.md`.
- **Orçamento mensal:** uma primeira versão por categoria compara valores pontuais ou recorrentes com movimentações confirmadas/conciliadas do mês; frequências além da mensal e reconciliação célula a célula seguem pendentes. Regras em `REGRAS_ORCAMENTO_MENSAL.md`.
- **Cartões:** cadastro, compras a crédito à vista ou parceladas, previsões, ciclos de fatura, pagamento integral e operações básicas pré-pagas estão implementados em uma primeira versão. As regras estão em `REGRAS_CARTOES.md` e ainda precisam ser conferidas com exemplos reais antes de afirmar equivalência com a planilha.

O esquema foi desenhado para preservar previsto versus confirmado e para impedir transferências sem duas contas ou com a mesma conta de origem/destino. Os cálculos atuais de saldo ainda dependem da validação semântica da planilha; regras de orçamento e cartão estão implementadas provisoriamente e aguardam conferência.

## Limitação da leitura atual

Esta etapa inspecionou a estrutura e os padrões das fórmulas sem registrar valores pessoais ou copiar fórmulas completas. Ela não valida ainda a paridade célula a célula nem resolve todas as convenções da planilha. A integração Google Drive não está disponível nesta sessão por política administrativa; a exportação `.xlsx` permitiu começar o inventário, e novas consultas à planilha original podem exigir a liberação dessa integração.
