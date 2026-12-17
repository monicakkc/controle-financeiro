# Finanças Pessoais

Um sistema para organizar a vida financeira em um só lugar: o que entrou, o que saiu, o que está previsto, o que foi parcelado no cartão, quanto falta para cada objetivo e o que já está comprometido com dívidas.

A ideia é simples: em vez de espalhar planilhas, extratos e anotações, você registra uma vez e o sistema mantém os saldos, o orçamento do mês e os relatórios atualizados.

---

## Visão do mês

A tela inicial funciona como um resumo do seu momento financeiro:

- **Saldo de cada conta** hoje e a previsão até o fim do mês, agrupado por tipo — conta corrente, conta de aplicação, dinheiro e cartão pré-pago — com o subtotal de cada grupo e o total consolidado. Os cards do topo são separados por tipo em seções próprias — Conta corrente, Conta de aplicação (e Dinheiro/Cartão pré-pago, se existirem) — sem somar os tipos: cada seção tem saldo anterior, receitas, despesas, resultado, saldo atual e projetado só daquele tipo, e as compras de cartão têm seção própria (“Cartões”), só com despesas e resultado.
- **Aviso de saldo negativo**, quando as contas ou as previsões indicam que o dinheiro não vai cobrir os compromissos.
- **Movimentações do mês** em um só painel.
- **Pendências** em um cartão próprio: quantos itens estão vencidos ou vencendo e quanto falta pagar (com contador também no menu lateral).
- **Atalho para lançar** uma despesa ou receita sem sair da tela.

Dá para navegar entre meses e comparar o que foi planejado com o que realmente aconteceu.

## Lançar por texto

Você escreve (ou dita) do jeito que fala — por exemplo, *"paguei 87,50 no mercado hoje no cartão Nubank"* ou *"gastei 200 no crédito em 3x ontem"* — e o sistema monta uma **prévia do lançamento** com valor, data, tipo e categoria sugerida. Compras com a palavra “cartão”/“crédito” vão para o cartão independentemente do verbo; conta, cartão e categoria são localizados também por nome parcial, e a prévia oferece correção rápida (botões de sugestão e conversão entre conta e cartão) nos campos de baixa confiança.

Nada é gravado sem a sua confirmação: você revisa, ajusta o que quiser e só então salva. O reconhecimento acontece dentro da sua própria máquina, sem enviar seus dados para serviços externos.

## Movimentações

O coração do sistema: cada entrada e saída de dinheiro, com:

- data, valor, conta e categoria;
- descrição livre;
- situação (previsto ou realizado);
- histórico de alterações, para saber o que mudou e quando;
- cancelamento sem apagar o registro — o histórico financeiro continua confiável.

A lista é paginada, então continua rápida mesmo com anos de lançamentos. Também há busca por texto e filtros por tipo, conta, categoria, situação, origem e período, com os totais do filtro já calculados.

## Pendências

Uma tela para responder “o que vence agora?”: movimentações previstas/pendentes e sem liquidação, faturas abertas, parcelas de dívidas, aportes de objetivos e importações aguardando revisão — além dos alertas de orçamento acima de 100% e de saldo projetado negativo. Cada item tem atalho para o registro de origem, e há uma tabela de conciliação por conta (saldo inicial + entradas − saídas = saldo final, com os itens pendentes destacados).

## Recorrências

Aluguel, salário e contas fixas cadastrados uma vez geram **movimentações previstas todo mês**, sem relançar manualmente. Dá para gerar a próxima previsão de um item ou de todas as recorrências de um mês, pausar e encerrar regras, e agendar a geração mensal por comando (detalhes em `docs/RECORRENCIAS.md`). Gerar duas vezes não duplica, e mexer na regra não reescreve meses já gerados.

## Contas e categorias

**Contas** representam onde o dinheiro está, por tipo: **conta corrente**, **conta de aplicação**, dinheiro em espécie ou cartão pré-pago. Cada uma tem saldo próprio, e você pode ativá-las ou desativá-las conforme a fase da vida. Na Visão do mês, os saldos aparecem separados por tipo, com o subtotal de cada grupo.

**Categorias** organizam os gastos e as receitas (moradia, mercado, transporte, saúde, lazer…). Elas alimentam o orçamento, os relatórios e as sugestões de classificação na importação de extratos.

## Orçamento

Você define quanto pretende gastar em cada categoria no mês e acompanha o quanto já foi usado, com indicadores visuais de consumo.

- **Orçamento recorrente**: um valor que se repete todo mês sem precisar recriar.
- **Copiar o mês anterior**: reaproveita o planejamento e ajusta só o que mudou.
- **Encerrar uma recorrência** quando aquele gasto deixa de existir.

## Cartões

O módulo de cartões cobre tanto o crédito quanto o pré-pago:

**Cartão de crédito**
- compras à vista ou parceladas;
- agrupamento automático por fatura;
- fechamento de fatura e registro de pagamento integral;
- histórico da fatura e do pagamento, com fechamento, anulação e cancelamento preservados;
- as parcelas ainda não pagas aparecem como compromisso futuro, sem duplicar despesas.

**Cartão pré-pago**
- recargas e consumo do saldo;
- histórico de cada movimento, com cancelamento quando necessário.

Cada compra guarda seu próprio histórico de alterações, igual às movimentações.

## Importar extrato

Em vez de digitar linha por linha, você envia o arquivo do banco (CSV ou OFX, inclusive **fatura de cartão em OFX**) e o sistema:

1. lê o arquivo e mostra as colunas encontradas;
2. deixa você indicar o que é data, valor, descrição e tipo;
3. sugere a categoria de cada lançamento, com o **nível de confiança** da sugestão;
4. evita duplicar o que já foi importado (inclusive valores iguais em datas próximas);
5. mostra uma prévia para revisão antes de confirmar, com edição de categoria em lote.

Com o uso, ele aprende: as **regras de memória** guardam a categoria que você escolheu para cada descrição, têm prioridade sobre a categoria padrão e a próxima importação já vem classificada. Depois de importar, dá para ver o **relatório do lote** (o que entrou e por que o resto foi ignorado) e **desfazer a importação**, cancelando os registros criados com auditoria.

## Objetivos

Metas com prazo e valor, como reserva de emergência, viagem ou troca de carro. Cada aporte fica registrado, dá para editar ou cancelar, e o sistema mostra o quanto já foi guardado e quanto falta.

## Dívidas

Cadastro de dívidas com credor, saldo, parcelas e condições informadas por você. O sistema:

- registra os pagamentos, cada um vinculado à dívida;
- acompanha o quanto já foi pago e o que falta;
- mantém o histórico de alterações e de pagamentos;
- trata as parcelas de cartão ainda em aberto como parte do seu endividamento.

Os valores e condições são os que você informa — o sistema organiza, não consulta credores.

## Relatórios

Visão mensal por categoria, para responder perguntas como:

- para onde o dinheiro foi neste mês?
- quanto cada categoria consumiu do orçamento?
- como este mês se compara com os anteriores?

A página **Gráficos** complementa com tendência de 12 meses, distribuição por categoria, evolução do saldo consolidado, orçamento previsto × realizado e projeção × realizado — sempre com os dados em tabela e exportação CSV. Os gráficos aceitam filtros por período, conta, cartão e categoria.

## Exportar dados

Um botão gera um arquivo compactado com **todos os seus registros** em CSV: contas, categorias, movimentações, orçamentos, cartões, faturas, objetivos e dívidas.

Seus dados são seus: você pode levar tudo embora quando quiser, sem pedir para ninguém.

---

## Segurança e privacidade

- O acesso é individual, por login e senha; cada pessoa vê apenas os próprios dados.
- Quem ainda não tem conta pode **criar uma** na própria tela de login (nome de usuário, email de recuperação e senha) e editar nome/email em **Meu cadastro**.
- Se esquecer a senha, dá para recuperá-la pelo email de recuperação (**Esqueci minha senha** na tela de login). Como o sistema roda na rede local, o email pode ser simulado no log do servidor até haver um provedor SMTP configurado — detalhes em `docs/SEGURANCA_ACESSO.md`.
- A senha pode ser trocada em **Alterar senha**, sem depender do admin do Django.
- Muitas tentativas de senha errada bloqueiam temporariamente o acesso, inclusive no login do admin, dificultando ataques.
- O admin do Django fica desativado por padrão; quando habilitado, é somente leitura e restrito a superusuário.
- A conexão é criptografada por HTTPS, e o navegador é instruído a sempre usar a versão segura.
- O sistema roda dentro da sua própria rede, sem depender de serviços de terceiros. Para acessar de fora de casa, o caminho recomendado é uma VPN — não abra portas no roteador.
- Os lançamentos guardam histórico: alterações e cancelamentos ficam registrados, em vez de desaparecerem.

## Backup

O banco de dados é copiado e **criptografado** automaticamente **todos os dias**, e as cópias antigas são removidas depois de um tempo para não ocupar espaço sem limite. O sistema também permite **testar a restauração** de uma cópia sem tocar nos dados reais, para garantir que o backup realmente funciona quando for preciso.

## Demo pública (Vercel)

Uma demonstração com dados 100% fictícios pode ser publicada no Vercel
(Postgres/Neon), sem afetar a instalação doméstica em MySQL: login com o
usuário `demo` / senha `Demo#2026Ficticia` (sem cadastro aberto). O passo a
passo completo está em [`docs/DEMO_VERCEL.md`](docs/DEMO_VERCEL.md).

## Como começar

1. Acesse o endereço do sistema na sua rede e faça login.
2. Cadastre suas **contas** (onde o dinheiro está).
3. Revise as **categorias** e ajuste às suas.
4. Monte o **orçamento** do mês.
5. Comece a lançar: pelo formulário, pelo **Lançar por texto** ou importando o extrato do banco.

Não há dados de exemplo: o sistema começa vazio e mostra apenas o que você registrar.

---

## Para quem cuida do sistema

A instalação, o HTTPS local, as regras de cálculo, a restauração de backup e o relatório de qualidade estão documentados em [`docs/`](docs/), com destaque para:

- [`docs/RESTAURACAO_BACKUP.md`](docs/RESTAURACAO_BACKUP.md) — como verificar e restaurar uma cópia do banco.
- [`docs/SEGURANCA_ACESSO.md`](docs/SEGURANCA_ACESSO.md) — admin, troca de senha, limite de login e IP confiável.
- [`docs/RELATORIO_QA_FINAL_2026-12-13.md`](docs/RELATORIO_QA_FINAL_2026-12-13.md) — evidências de validação e operação.
- [`docs/ROTEIRO_MELHORIAS_2026-12-13.md`](docs/ROTEIRO_MELHORIAS_2026-12-13.md) — diagnóstico, prioridades e roteiro de melhorias.
- [`docs/REGRAS_SALDOS_E_PAINEL.md`](docs/REGRAS_SALDOS_E_PAINEL.md) — como os saldos e o painel são calculados.
- [`docs/REGRAS_ORCAMENTO_MENSAL.md`](docs/REGRAS_ORCAMENTO_MENSAL.md) e [`docs/REGRAS_CARTOES.md`](docs/REGRAS_CARTOES.md) — regras de orçamento e cartões.
- [`docs/HTTPS_ACESSO_LOCAL.md`](docs/HTTPS_ACESSO_LOCAL.md) — certificado e acesso na rede local.
