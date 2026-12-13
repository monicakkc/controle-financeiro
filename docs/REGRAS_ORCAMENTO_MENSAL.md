# Orçamento mensal por categoria

**Estado:** primeira versão funcional; recorrências e comparação célula a célula com a planilha permanecem fora desta entrega.

- Cada linha associa uma categoria a um mês, ano e valor planejado positivo em BRL.
- Uma categoria só pode ter um plano por mês. Receitas e despesas usam a natureza da categoria.
- O realizado vem de movimentações confirmadas ou conciliadas e de compras de cartão realizadas, agrupadas pela data de competência/data de compra.
- Estornos/reembolsos deduzem as despesas realizadas na mesma categoria.
- Previstas, pendentes e canceladas não entram no realizado.
- A diferença de receita é realizado menos planejado; a diferença de despesa é planejado menos realizado.
- Planos de meses encerrados podem ser consultados, mas não editados nem excluídos pela interface. Isso preserva o histórico sem reescrita silenciosa.
- Uma recorrência mensal pode começar no mês atual ou em um mês futuro, com término opcional. Ela aparece automaticamente em cada mês do intervalo sem criar cópias no banco.
- Um plano mensal pontual tem prioridade sobre a recorrência da mesma categoria naquele mês.
- Uma recorrência ativa não pode ser editada retroativamente. Para mudar o valor, encerre-a após o mês atual e crie uma nova com início no mês seguinte. Os períodos anteriores continuam ligados à regra antiga.
- A cópia manual do mês anterior continua disponível e só preenche categorias sem plano no destino.
- Frequências semanais/anuais, rateio entre categorias e premissas da planilha ainda não estão implementados.

Previsões de compras de cartão não entram no realizado. Ao confirmar uma previsão como realizada, o valor passa a compor a despesa da categoria. Não registre essa mesma compra como uma despesa comum em Movimentações.
