# Recorrências de receitas e despesas

Recorrências geram **movimentações previstas** (pendentes) todo mês, para
aluguel, salário, assinaturas e contas fixas — sem relançar manualmente.

## Como funciona

- Cada regra (`RecurringMovement`) tem tipo (receita, despesa ou
  transferência própria), valor, conta, categoria, **dia do mês**, início,
  término opcional, ativo/inativo e observação.
- Dias inexistentes são ajustados ao último dia do mês (ex.: dia 31 em
  fevereiro vira 28/02).
- A geração é **idempotente**: rodar duas vezes não duplica. Há verificação
  no serviço e restrição única no banco por `(recorrência, competência)`.
- Alterações na regra valem **só para o futuro**: movimentos já gerados
  nunca são reescritos (meses encerrados permanecem intactos).
- Criação, alteração, pausa/reativação e encerramento são auditados
  (`RecurringMovementAudit`); cada movimento gerado também tem sua
  auditoria de criação.
- Na tela **Recorrências** (`/recorrencias/`) dá para criar, editar,
  pausar/reativar, encerrar, gerar a próxima competência de um item e
  gerar todas as previsões de um mês escolhido.
- Competência **ainda não gerada conta como prevista** na projeção da Visão
  do mês e em Pendências (virtualmente, sem gravar lançamento): uma regra
  de jan–mai/2027 já aparece nesses meses antes da geração mensal. Quando a
  geração cria o lançamento daquela competência, ela sai da virtual para
  não contar em dobro.

## Comando de gerenciamento

Gera as previsões do mês seguinte para todos os usuários com recorrências
ativas (padrão) ou de um mês específico:

```bash
# Simulação: mostra o que seria criado, sem gravar
docker compose exec web python manage.py generate_recurring_movements --dry-run

# Mês específico
docker compose exec web python manage.py generate_recurring_movements --month 2027-01

# Somente um usuário
docker compose exec web python manage.py generate_recurring_movements --username maria
```

## Agendamento mensal (cron na VM)

O script `setup-recurring-cron.sh` instala o wrapper e a tarefa `/etc/cron.d/finapp-recurring` (dia 1º de cada mês, às 06h, com log em `/var/log/finapp-recurring.log`) e valida a instalação com `--dry-run`, sem gravar nada:

```bash
sudo bash /mnt/hgfs/setup-recurring-cron.sh
# ou, ja copiado para /opt/finapp:
sudo bash /opt/finapp/setup-recurring-cron.sh
```

Para a primeira geração real, rode manualmente `finapp-recurring-generate` (o agendamento mensal apenas repete esse comando). O equivalente manual, se preferir montar o crontab na mão:

```cron
0 6 1 * * cd /opt/finapp && docker compose exec -T web python manage.py generate_recurring_movements >> /var/log/finapp-recorrencias.log 2>&1
```

Para validar a instalação do cron, rode antes o mesmo comando com
`--dry-run` e confira a saída.
