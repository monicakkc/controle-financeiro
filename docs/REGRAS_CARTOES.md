# Cartões e compras — primeira versão

O cadastro de cartões e o primeiro registro de compras estão disponíveis:

- **Crédito:** nome, limite opcional, dia de fechamento, dia de vencimento e conta pagadora obrigatória.
- **Pré-pago:** nome; não usa limite de crédito, fechamento, vencimento ou conta pagadora.
- Os dias de fechamento e vencimento aceitam valores de 1 a 31; para um dia inexistente no mês, a projeção usa o último dia daquele mês.

Faturas de crédito podem ser conferidas, fechadas e pagas integralmente. Pagamentos parciais, tarifas e juros ainda não estão implementados.

## Leitura estrutural da aba Cartões

- A aba está organizada em blocos mensais com os campos **Data**, **Descrição** e **Valor**, além de totais.
- Há fórmulas `XLOOKUP` que usam uma seleção em cada linha para buscar dados na aba **Orçamento** (colunas C, D e F). A estrutura da planilha não define completamente o ciclo de fechamento, vencimento ou cálculo das parcelas.
- Conforme confirmado pela usuária, compras de meses atual e anteriores são realizadas; meses futuros são previsões. O controle abaixo aplica essa regra e divide os valores na fatura projetada.

O cadastro web agora permite editar cartão ativo e desativar/reativar o cadastro. A desativação preserva os dados e não exclui histórico futuro.

## Compras e previsões

- Uma compra é registrada por cartão de crédito, data de compra/competência, descrição, categoria de despesa, valor e situação.
- Ao cadastrar uma compra com data no mês atual ou em mês anterior, ela começa como **realizada**. Uma data em mês futuro começa como **previsão**.
- Uma previsão não entra no realizado. Quando a compra prevista efetivamente acontecer, edite sua situação para **Realizada**. Se não acontecer, cancele o registro; o histórico fica preservado.
- Compras realizadas entram nas despesas do painel e no orçamento da categoria. Elas só alteram o saldo bancário quando o pagamento da fatura é registrado.
- Na Visão do mês, os cards por cartão de crédito seguem a **fatura que vence no mês exibido** (mesma regra da tela de Faturas): entram as compras até o fechamento daquela fatura — compra depois do fechamento aparece só na fatura seguinte. Já o Resultado por competência das seções de contas continua pela data de compra.
- A tela **Compras do cartão** usa o mesmo período: o mês escolhido é o do **vencimento da fatura**, então a lista e os totais mostram as compras até o fechamento daquela fatura (compra após o fechamento aparece só no mês seguinte).
- Para evitar duplicidade, não registre a mesma compra de cartão também como despesa comum em Movimentações. Estorno de compra no cartão e cartão pré-pago ficam para etapas próprias.
- Contas, categorias e cartões têm cadastro, consulta, edição e desativação/reativação. A desativação é usada no lugar de exclusão física para preservar referências e histórico financeiro.
- Criação, edição e cancelamento de compras deixam uma trilha de alterações consultável.

## Faturas projetadas — premissa provisória

- A data da compra determina o ciclo: compras até o dia de fechamento (inclusive) entram no fechamento daquele mês; as posteriores passam ao fechamento seguinte.
- O dia de vencimento é colocado no mês do fechamento quando a data resultante fica depois do fechamento; caso contrário, vai para o mês seguinte. Dias inexistentes são ajustados ao último dia do mês.
- A tela agrupa realizado e previsão por cartão, período da fatura e mês de vencimento. Depois do fechamento, mostra a revisão congelada e o pagamento associado.
- Compras no próprio dia de fechamento são incluídas no ciclo que fecha naquele dia. O sistema não registra horário; confirmar a compra pode levar a outra regra em alguns emissores.
- Conferir a premissa de ciclo com uma fatura real antes de depender do valor projetado.

## Compras parceladas

- O cadastro guarda uma compra principal com valor total, data, cartão, categoria e quantidade de parcelas (1 a 48). Cada parcela aparece como um lançamento vinculado à compra e entra na fatura do ciclo correspondente.
- O valor é dividido em centavos; diferenças de arredondamento ficam nas primeiras parcelas, de modo que a soma das parcelas sempre corresponda ao total informado.
- A primeira parcela usa a data da compra; as seguintes usam o mesmo dia nos meses seguintes, ajustado para o último dia do mês quando necessário. A regra de fechamento da fatura atribui cada parcela ao ciclo.
- Quando a compra já foi realizada, todas as parcelas são realizadas desde a data da compra, inclusive as de faturas futuras. A compra com data em mês futuro começa como previsão e pode ser editada quando ocorrer.
- Editar ou cancelar uma compra atualiza ou cancela o conjunto de parcelas e preserva cada versão no histórico. Se alguma parcela já estiver em fatura fechada, primeiro é necessário anular essa fatura.
- Cada parcela entra no orçamento do mês previsto para sua cobrança; o pagamento posterior da fatura não contabiliza a despesa novamente.
- Compras parceladas já realizadas também aparecem na seção de dívidas, com saldo calculado pelas parcelas que ainda não estão em faturas pagas. Esse quadro é derivado das compras e pagamentos de fatura; não cria despesa, parcela ou pagamento de dívida adicional.
- Compras parceladas futuras continuam como previsão de compra e nas faturas/projeções futuras; só entram no quadro de dívidas quando a compra for marcada como realizada.

## Cartões pré-pagos

- Cada cartão mantém o próprio saldo. O saldo inicial é lançado uma vez, com data-base; se começar zerado, não é necessário criar esse registro.
- Um crédito/recarga pode ter uma conta bancária ou de dinheiro de origem, mas ela é opcional. Com conta informada, o crédito realizado reduz o saldo dessa conta; sem conta, registra um crédito externo, como benefício de alimentação. Em ambos os casos aumenta o saldo pré-pago, sem entrar como despesa ou orçamento.
- Uma compra pré-paga exige categoria. Compra realizada reduz o saldo do cartão e entra nas despesas e no orçamento daquela categoria, sem debitar novamente uma conta bancária.
- Saldo inicial, recarga e compra têm CRUD e histórico. Cancelar preserva o registro e retira seu efeito dos saldos e relatórios.
- Créditos/recargas e compras futuras são previsões. Quando ocorrerem, altere a situação para realizada; créditos vinculados a uma conta afetam a projeção do saldo bancário, enquanto créditos externos afetam apenas o saldo pré-pago. A compra entra no realizado quando confirmada.
- O saldo do cartão é o saldo inicial mais recargas realizadas menos compras realizadas, até a data atual. Saldo negativo é exibido para facilitar a conferência de lançamentos; o sistema ainda não bloqueia uma compra acima do saldo disponível.

## Fechamento e pagamento integral

- Só é possível fechar depois que o dia de fechamento passou e quando todas as previsões daquele ciclo foram realizadas ou canceladas. O fechamento grava o valor e os itens para preservar a fatura conferida.
- Uma compra em ciclo fechado não pode ser editada nem cancelada pelo aplicativo. Isso protege o total usado para o pagamento.
- Uma fatura fechada sem pagamento ativo pode ser anulada. A versão anulada permanece no histórico; depois da correção das compras, uma nova revisão pode ser fechada para o mesmo ciclo.
- O pagamento é integral. A conta de saída e a data são informadas; por padrão, a conta pagadora cadastrada no cartão vem selecionada.
- O pagamento reduz o saldo da conta escolhida, mas não é somado novamente às despesas. A compra já entrou no orçamento quando ficou realizada.
- Se o extrato bancário CSV incluir esse pagamento, registre-o pela tela da fatura e deixe a linha correspondente desmarcada na importação. Assim o débito sai da conta sem criar uma segunda despesa. Linhas com descrição sugestiva ficam desmarcadas inicialmente; a tela de pagamento também alerta se já houver uma saída importada correspondente.
- É possível corrigir os dados do pagamento ou cancelá-lo. Cancelar retira o débito do saldo calculado e reabre a fatura para registrar novamente.
- Não há pagamento parcial, renegociação, juros ou tarifas nesta etapa. Conferir a fatura real antes de usar o valor para uma decisão financeira.
