# Lançar por texto: texto e voz

## Primeiro recorte

O atalho **Lançar por texto** fica no topo da Visão do mês. Ele aceita receitas e despesas, transferências entre contas próprias e compras no cartão de crédito, por texto ou voz. As regras de interpretação rodam na aplicação local; não há chamada a uma API externa de IA. O sistema abre uma prévia editável; somente o botão **Confirmar e salvar** grava os dados.

O ditado é acionado pelo **botão de microfone** (ícone, no painel da Visão do mês — que fica no começo da página — e na página do lançamento). Ao tocar, o navegador pede autorização para o microfone do dispositivo (`getUserMedia`); negando, a tela explica como liberar nas configurações do site. Com permissão, o reconhecimento de voz em português (`pt-BR`) do navegador transcreve para o campo de texto. Se o navegador oferecer o pacote local pt-BR (`processLocally`), a transcrição acontece no próprio dispositivo e um botão opcional baixa esse pacote; sem o pacote local, usa o reconhecimento padrão do navegador (que pode usar o serviço online do próprio navegador — a tela avisa). Sem reconhecimento de voz no navegador, o botão fica desabilitado com explicação e o texto continua disponível. Nada é enviado ao servidor da aplicação antes da prévia confirmada.

Exemplos aceitos:

- `Paguei R$ 84,90 no mercado hoje na conta Santander`
- `Paguei R$ 84,90 no mercado hoje no cartão Nubank` (qualquer verbo de despesa com “cartão”/“crédito” vira compra no cartão)
- `Gastei R$ 200 no crédito Itaú ontem`
- `Parcelei R$ 900 em 10x no cartão Itaú hoje`
- `Recebi R$ 5.200,00 de salário ontem na conta Itaú`
- `Caiu meu salário de R$ 5.200 hoje na Santander` (nome parcial da conta)
- `Vou pagar R$ 1.200,00 de IPVA em 15/01/2027`
- `Pagar aluguel de R$ 1800 dia 20 na conta Santander` (infinitivo sem “vou” com dia futuro)
- `Vou pagar o aluguel dia 15 de janeiro`
- `Vou receber R$ 5.200,00 de salário em 05/01/2027`
- `Transferi R$ 200,00 da conta Santander para a conta Nubank hoje`
- `Comprei R$ 300,00 em 3x no cartão Nubank na categoria Eletrônicos`
- `Vou comprar R$ 89,90 no cartão Nubank em 15/01/2027 na categoria Alimentação`
- `Comprei por oitenta e quatro reais e noventa centavos no mercado hoje na conta Santander`
- `Paguei R$ 1200.00 no mercado hoje na conta Santander` (ponto decimal também é aceito)

Conta, cartão e categoria são localizados pelo nome completo **ou pelos tokens distintivos** (ex.: “Santander” encontra “Conta Santander”; “Nubank” encontra “Nubank Platinum” como sugestão). Se a mesma marca existe como conta e como cartão, a palavra “cartão/crédito” ou “conta/débito” desempata; sem nenhuma das duas, a prévia sugere as duas opções e permite converter movimentação ⇄ compra no cartão sem recomeçar. Transferências exigem conta de origem e destino diferentes e não viram receita nem despesa. Compras de cartão usam o fluxo oficial de compra parcelada: criam parcelas, dívidas derivadas e previsões nas faturas sem lançar uma despesa bancária duplicada. Informe o valor total da compra ao parcelar; expressões como `3x de R$ 100` são recusadas por ambiguidade. Pagamentos de fatura continuam na tela Cartões > Faturas. Se a frase não indicar data em um lançamento realizado, a prévia sugere hoje e avisa para conferir. Previsões exigem uma data futura. Datas podem ser informadas como `DD/MM/AAAA`, `AAAA-MM-DD`, `dia 15 de janeiro`, `vencimento dia 20`, dia da semana (“na sexta”), “mês que vem dia 10” ou “hoje”, “ontem” e “amanhã”. A descrição gravada é extraída da frase (sem valor, data, verbo e nomes de conta/cartão), com a frase original preservada como referência.

## Confiança, casos extras e desfazer

A prévia mostra a **confiança de cada campo** (tipo, data, valor, conta/cartão e categoria) e avisa quando algo não foi reconhecido pelo nome (por exemplo, uma conta citada que não está cadastrada). Quando há sugestões (contas/cartões parecidos, categorias prováveis), a prévia oferece **correção rápida** em botões que preenchem o campo correspondente, além do botão de converter movimentação ⇄ compra no cartão. A categoria pode ser sugerida pelo nome, por regras de memória da importação, por palavras-chave conhecidas (mercado → Alimentação, aluguel → Moradia, farmácia → Saúde etc.) ou pelo seu histórico de lançamentos parecidos; ao confirmar, a descrição limpa e a categoria escolhida são memorizadas (mesma memória da importação) para as próximas sugestões. Regras adicionais do interpretador:

- `vencimento dia 20` / `vence dia 10` definem o dia do vencimento no mês corrente ou no seguinte, conforme realizado/previsto;
- `boleto` sem verbo explícito é interpretado como despesa (planejada se houver vencimento);
- `pix` recebido/pago segue os verbos de receita e despesa (`recebi um pix...`, `paguei um pix...`).

Depois de confirmar, o painel inicial mostra o **último lançamento por texto** com um botão **Desfazer**, que cancela o registro criado (com auditoria) sem apagar o histórico. Compras parceladas com parcelas em fatura fechada não podem ser desfeitas por esse atalho.

## Limites atuais

Pagamentos de fatura, compras pré-pagas, ajustes, reembolsos, recorrências, datas expressas apenas por mês (“em janeiro”, sem dia) e frases com duas intenções (“recebi X e paguei Y”) pedem que a pessoa reformule (um lançamento por vez) ou use o formulário estruturado. Valores por extenso complexos (milhões, “e cinquenta centavos” sem a parte inteira) seguem fora. A interpretação é determinística e limitada; ela não inventa dados nem grava sem confirmação.
