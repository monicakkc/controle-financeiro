# Plano de implementação do aplicativo

O desenvolvimento segue fatias pequenas. Cada etapa preserva os dados anteriores e fecha com uma regra de negócio documentada e uma conferência na interface antes de avançar.

## Estado atual

| Etapa | Conteúdo | Estado |
|---|---|---|
| Infraestrutura pessoal | Ubuntu em VM, Podman/Compose, MySQL local, backup criptografado e HTTPS com Caddy na rede doméstica | Implantado; CA confiada no computador principal |
| Cadastros e acesso | Login, contas, categorias, cartões, edição e desativação sem apagar histórico | Disponível |
| Lançamentos e orçamento | Movimentações com histórico, saldos operacionais e orçamento mensal/recorrente | Disponível; regras ainda são provisórias frente à planilha |
| Cartão de crédito | Compras à vista ou parceladas, previsões, faturas projetadas/fechadas, pagamento integral e histórico | Implementado e conferido. Compra parcelada realizada aparece como dívida derivada das parcelas em aberto, sem criar lançamento ou dívida manual; teste cancelado e saldo derivado retornou ao valor anterior |
| Cartão pré-pago | Saldo inicial, créditos externos ou vinculados a conta, compras por categoria, saldo separado e histórico | Implementado no código; aguardando implantação e conferência |
| Projeção de caixa | Saldo efetivo e saldo de fim de período com movimentações previstas, transferências e faturas de cartão | Fluxo conferido na interface com parcela planejada e realizada; correção local da exibição do sinal na tabela de projeção aguarda implantação |
| Importação de extratos | CSV com conta, separador, mapeamento, prévia, validação de linhas, detecção de duplicidades, seleção, auditoria e memória editável de categorias; leitura bancária OFX/QFX adicionada | CSV já validado com Santander. Leitor OFX/QFX implementado e parser validado com amostra sintética; teste com extrato real adiado até a usuária ter um arquivo. Exige migração na VM |
| Objetivos | Valor-alvo, prazo, conta de caixinha, saldo inicial, aportes e retiradas planejados/realizados, transferências e histórico | Validado na interface com dados fictícios: conta própria da caixinha, aporte planejado e realizado, atualização de saldo/progresso, transferência sem efeito em receitas/despesas e histórico. Aporte cancelado, objetivo arquivado e conta de teste desativada; totais restaurados |
| Relatórios mensais | Totais confirmados por categoria e tendência de seis meses, com cartões e pré-pagos incluídos | Conferido com aporte de teste realizado: transferência não alterou receitas, despesas, resultado nem totais do relatório |
| Dívidas | Credor, saldo atual, valor original, parcela, taxa mensal, pagamentos previstos/realizados e histórico | Validado na interface com dados fictícios: projeção de parcela informada, bloqueio de parcela futura realizada, despesa única ao confirmar e reversão ao cancelar. Os registros de teste foram arquivados/cancelados conforme solicitado. Saldos e condições permanecem sob lançamento manual; comparação com demonstrativos de credores ficou fora do escopo |
| Acesso móvel | Navegação, tabelas e conteúdo em tela estreita | Conferido no celular: menu lateral abre e funciona; tabelas permitem rolagem horizontal |
| Acesso e permissões | Proteção das telas privadas e operações que alteram dados | Revisão estática das rotas: todas as telas financeiras exigem login e operações de alteração usam POST |
| Backup e recuperação | Backup diário cifrado, conferência e restauração isolada da aplicação | Validação integrada concluída na VM: chave e backup descriptografados, gzip conferido, SQL importado, migrações aplicadas, arquivos estáticos coletados e Django respondeu HTTP 200. Banco ativo não foi conectado nem alterado; contêineres e rede temporários foram removidos |
| Exportação | Baixar dados próprios em formato reutilizável | Conferida na aplicação: arquivo ZIP/CSV baixado corretamente, com cadastros e históricos, IDs de relacionamento e manifesto |
| Alertas do painel | Saldo negativo, movimentações sem liquidação e ajustes sem direção | Alertas mostram os dados que os acionam, até cinco registros com links para edição e contagem total; falta publicar e conferir na interface |
| Lançar por texto | Registrar receita, despesa, transferência entre contas próprias ou compra de cartão por texto/voz com prévia | Validado na VM com transferência teste e compras futura/parcelada: contas e cartões reconhecidos, tipos/valores/datas/parcelas corretos, sem duplicação bancária; todos os testes foram cancelados preservando histórico e totais voltaram ao valor original. Ditado local ficou indisponível no navegador usado, então a voz não foi revalidada |

## Próximas etapas

### 1. Validar importação OFX/QFX na VM

- Conferir com uma cópia de extrato CSV, mapeando data, descrição e valor antes de selecionar as linhas.
- O extrato Santander foi importado após remover manualmente as linhas introdutórias. Depois do ajuste, o arquivo original foi reconhecido e os lançamentos anteriormente importados apareceram como duplicados na prévia.
- O CSV de amostra do Nubank possui coluna identificadora que pode ser mapeada para reduzir risco de duplicação em reimportações.
- Confirmar que possíveis duplicidades são sinalizadas e que somente as linhas selecionadas viram movimentações.
- Aplicar a nova migração e publicar o leitor OFX/QFX.
- O teste com arquivo real está adiado porque ainda não há OFX/QFX disponível. Quando houver um, importar pela prévia e conferir data, descrição, sinal, identificador e duplicidades antes de confirmar linhas.
- Arquivos OFX de cartão de crédito são recusados nesta importação; compras devem ser tratadas pela área Cartões para evitar duplicidade.

### 2. Validar lançamento assistido ampliado na aplicação

- Conferir o ditado local em um navegador/dispositivo com reconhecimento pt-BR disponível.
- Publicar e conferir na interface os detalhes de movimentações sem liquidação e ajustes sem direção.
- Ampliar a interpretação em fatias pequenas, mantendo a prévia obrigatória e sem enviar informações financeiras a serviços externos.

## Regras para avançar

- Não importar dados financeiros da planilha sem uma prévia revisável.
- Não tratar previsão como realizado; as mudanças de estado precisam ficar auditáveis.
- Fechar uma regra financeira com exemplo simples antes de ampliar a tela ou automatizar cálculo.
- Preservar históricos, cadastros vinculados e backups ao evoluir o esquema.

## Regra aprovada para compras parceladas

Compras parceladas já realizadas contam como realizadas desde o dia da compra; as parcelas futuras aparecem em seus meses/faturas correspondentes. Compras em meses futuros começam como previsão.
