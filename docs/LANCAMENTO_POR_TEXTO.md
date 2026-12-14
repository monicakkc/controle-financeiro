# Lançar por texto: texto e voz

## Primeiro recorte

O atalho **Lançar por texto** fica no topo da Visão do mês. Ele aceita receitas e despesas, transferências entre contas próprias e compras no cartão de crédito, por texto ou voz. As regras de interpretação rodam na aplicação local; não há chamada a uma API externa de IA. O sistema abre uma prévia editável; somente o botão **Confirmar e salvar** grava os dados.

O ditado usa o reconhecimento local do navegador em português (`pt-BR`) quando disponível. O aplicativo exige `processLocally`; não usa reconhecimento online como alternativa. Se necessário, a pessoa pode solicitar pelo botão a instalação do pacote de idioma no próprio navegador. O navegador pode pedir permissão para acessar o microfone. Quando o dispositivo não oferece reconhecimento local em português, o ditado fica desativado e o lançamento por texto continua disponível.

Exemplos aceitos:

- `Paguei R$ 84,90 no mercado hoje na conta Santander`
- `Recebi R$ 5.200,00 de salário ontem na conta Itaú`
- `Vou pagar R$ 1.200,00 de IPVA em 15/01/2027`
- `Vou receber R$ 5.200,00 de salário em 05/01/2027`
- `Transferi R$ 200,00 da conta Santander para a conta Nubank hoje`
- `Comprei R$ 300,00 em 3x no cartão Nubank na categoria Eletrônicos`
- `Vou comprar R$ 89,90 no cartão Nubank em 15/01/2027 na categoria Alimentação`

Se conta, cartão ou categoria não for reconhecido pelo nome cadastrado, o campo fica para seleção manual na prévia. Transferências exigem conta de origem e destino diferentes e não viram receita nem despesa. Compras de cartão usam o fluxo oficial de compra parcelada: criam parcelas, dívidas derivadas e previsões nas faturas sem lançar uma despesa bancária duplicada. Informe o valor total da compra ao parcelar; expressões como `3x de R$ 100` são recusadas por ambiguidade. Pagamentos de fatura continuam na tela Cartões > Faturas. Se a frase não indicar data em um lançamento realizado, a prévia sugere hoje e avisa para conferir. Previsões exigem uma data futura específica. Datas podem ser informadas como `DD/MM/AAAA` ou `AAAA-MM-DD`; `hoje`, `ontem` e `amanhã` também são aceitos em lançamentos realizados.

## Confiança, casos extras e desfazer

A prévia mostra a **confiança de cada campo** (tipo, data, valor, conta/cartão e categoria) e avisa quando algo não foi reconhecido pelo nome (por exemplo, uma conta citada que não está cadastrada). Regras adicionais do interpretador:

- `vencimento dia 20` / `vence dia 10` definem o dia do vencimento no mês corrente ou no seguinte, conforme realizado/previsto;
- `boleto` sem verbo explícito é interpretado como despesa (planejada se houver vencimento);
- `pix` recebido/pago segue os verbos de receita e despesa (`recebi um pix...`, `paguei um pix...`).

Depois de confirmar, o painel inicial mostra o **último lançamento por texto** com um botão **Desfazer**, que cancela o registro criado (com auditoria) sem apagar o histórico. Compras parceladas com parcelas em fatura fechada não podem ser desfeitas por esse atalho.

## Limites atuais

Pagamentos de fatura, compras pré-pagas, ajustes, reembolsos, recorrências, datas expressas apenas por mês e frases ambíguas pedem que a pessoa reformule ou use o formulário estruturado. A interpretação é determinística e limitada; ela não inventa dados nem grava sem confirmação.
