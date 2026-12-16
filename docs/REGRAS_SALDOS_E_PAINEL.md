# Regras provisórias de saldos e painel

**Estado:** primeira implementação do painel; as regras ainda não foram conciliadas célula a célula com a planilha original.

## Período selecionado

- O mês e o ano são escolhidos na própria página; sem seleção, o painel abre no mês corrente de São Paulo.
- Receitas, despesas e estornos do mês são agrupados pela data de competência.
- Somente movimentações confirmadas ou conciliadas entram nos valores realizados. Previstas, pendentes e canceladas ficam fora.
- Despesas líquidas são despesas menos estornos/reembolsos associados a categorias de despesa.
- Compras de cartão marcadas como realizadas somam às despesas do mês pela data da compra. Previsões de cartão não entram no realizado.
- Resultado do mês é receitas menos despesas líquidas. Transferências e ajustes não são receitas nem despesas.

## Saldo atual por conta

- Começa no saldo de abertura informado para a conta na data-base.
- Somam-se entradas e estornos e subtraem-se despesas liquidadas e pagamentos integrais de faturas, desde que a data de liquidação/pagamento seja posterior à data-base e até hoje.
- Transferências debitam a conta de origem e creditam a conta de destino. Elas não alteram receitas, despesas ou resultado.
- Compra no cartão não altera saldo bancário. O pagamento integral de uma fatura fechada reduz a conta de saída pela data de pagamento, sem contar a compra como despesa novamente.
- Crédito realizado no cartão pré-pago aumenta seu saldo próprio. Se uma conta de origem for informada, ela também é reduzida; sem conta, o crédito é externo e não altera saldos bancários. Créditos não são despesas. Compras do pré-pago entram nas despesas pela categoria, sem debitar a conta bancária novamente.
- Previstas e pendentes não alteram o saldo atual.
- Movimentações confirmadas/conciliadas sem data de liquidação não alteram saldos e são sinalizadas no painel.
- Ajustes de saldo ficam fora do cálculo porque o modelo atual não informa se o ajuste aumenta ou reduz o saldo; o painel sinaliza essa pendência.
- O consolidado soma as contas ativas em BRL. Câmbio e contas em outras moedas ainda não são suportados na interface.
- Tipos de conta: **conta corrente** (`bank`), **conta de aplicação** (`investment`), dinheiro (`cash`) e cartão pré-pago (`prepaid`). Na Visão do mês, “Contas e saldos” agrupa as contas ativas por tipo presente, com subtotal anterior/atual/projetado por grupo; o consolidado é a soma dos grupos.

## Saldo ao fim do período e projeção

- Para um mês já encerrado, o painel mostra o saldo efetivo no último dia do mês selecionado.
- Para o mês atual ou um mês futuro, parte do saldo efetivo na data de hoje e aplica os eventos esperados até o último dia selecionado.
- Movimentações previstas e pendentes usam o vencimento, quando informado; sem vencimento usam competência. Uma movimentação confirmada/conciliada sem liquidação também usa vencimento ou competência como data estimada, sem alterar o saldo atual.
- Transferências previstas aparecem como saída na origem e entrada no destino. Ajustes seguem fora porque ainda não informam direção.
- Faturas de cartão em formação entram pelo total projetado no mês de vencimento; faturas fechadas e não pagas entram pelo valor fechado. Pagamentos já feitos até hoje já estão no saldo atual; pagamentos de fatura nunca são somados de novo como despesa.
- Créditos/recargas pré-pagos futuros vinculados a uma conta reduzem essa conta na projeção, sem entrar nas despesas. Créditos externos futuros não alteram saldos bancários. Compras futuras do cartão pré-pago ainda não entram no realizado nem no saldo bancário projetado.
- Eventos previstos/pendentes com data anterior ou igual a hoje e faturas vencidas ainda não pagas são tratados como saída no próximo dia para a projeção e aparecem na lista de itens. A projeção pode mudar conforme esses itens sejam confirmados, cancelados ou pagos.

## Limites desta entrega

Essas regras implementam uma visão operacional inicial e explicável. O inventário da planilha registra dependências cruzadas entre Fluxo Caixa, Orçamento, Cartões e Acompanhamento; portanto, ainda não se afirma equivalência com os cálculos da planilha. A próxima validação da descoberta deve comparar exemplos fictícios de saldo inicial/final, competência versus liquidação, estornos e transferências.
