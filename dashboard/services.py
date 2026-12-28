from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from .models import (
    CardInvoice,
    CardInvoicePayment,
    CardTransaction,
    CsvImportBatch,
    DebtPayment,
    FinancialAccount,
    FinancialMovement,
    GoalContribution,
    MonthlyBudget,
    MonthlyBudgetRecurrence,
    PaymentCard,
    PrepaidCardEntry,
    RecurringMovement,
)
from .card_services import card_statement_snapshot, prepaid_card_balance


ZERO = Decimal("0.00")
POSTED_STATUSES = (FinancialMovement.Status.CONFIRMED, FinancialMovement.Status.RECONCILED)


def _total(queryset):
    return queryset.aggregate(total=Sum("amount"))["total"] or ZERO


def _balances_as_of(user, accounts, as_of, _movements=None, _payments=None, _prepaid_loads=None):
    # Listas pré-carregadas (ex.: balance_evolution) são filtradas por as_of
    # aqui dentro; sem elas, cada chamada consulta o banco como antes.
    balances = {
        account.pk: (account.opening_balance if account.opening_date <= as_of else ZERO)
        for account in accounts
    }
    accounts_by_id = {account.pk: account for account in accounts}
    movements = _movements if _movements is not None else FinancialMovement.objects.filter(
        user=user,
        status__in=POSTED_STATUSES,
        settlement_date__isnull=False,
        settlement_date__lte=as_of,
    ).select_related("account", "destination_account")
    for movement in movements:
        if movement.settlement_date > as_of:
            continue
        account = accounts_by_id.get(movement.account_id)
        if account and movement.settlement_date > account.opening_date:
            if movement.movement_type in (FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.REFUND):
                balances[account.pk] += movement.amount
            elif movement.movement_type in (FinancialMovement.MovementType.EXPENSE, FinancialMovement.MovementType.TRANSFER):
                balances[account.pk] -= movement.amount
            elif movement.movement_type == FinancialMovement.MovementType.ADJUSTMENT:
                if movement.adjustment_direction == FinancialMovement.AdjustmentDirection.INCREASE:
                    balances[account.pk] += movement.amount
                elif movement.adjustment_direction == FinancialMovement.AdjustmentDirection.DECREASE:
                    balances[account.pk] -= movement.amount
                # Ajuste legado sem direção permanece fora do saldo (sinalizado no painel).
        destination = accounts_by_id.get(movement.destination_account_id)
        if (
            movement.movement_type == FinancialMovement.MovementType.TRANSFER
            and destination
            and movement.settlement_date > destination.opening_date
        ):
            balances[destination.pk] += movement.amount

    payments = _payments if _payments is not None else CardInvoicePayment.objects.filter(
        user=user, is_cancelled=False, paid_date__lte=as_of
    ).select_related("account")
    for payment in payments:
        if payment.paid_date > as_of:
            continue
        account = accounts_by_id.get(payment.account_id)
        if account and payment.paid_date > account.opening_date:
            balances[account.pk] -= payment.amount
    prepaid_loads = _prepaid_loads if _prepaid_loads is not None else PrepaidCardEntry.objects.filter(
        user=user,
        entry_type=PrepaidCardEntry.EntryType.LOAD,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__lte=as_of,
        account_id__in=list(accounts_by_id),
    ).select_related("account")
    for load in prepaid_loads:
        if load.event_date > as_of:
            continue
        if load.account_id in balances and load.event_date > load.account.opening_date:
            balances[load.account_id] -= load.amount
    return balances


def balances_before(user, period_start, accounts):
    """Saldos reais no fim do dia anterior a `period_start` (transportados).

    Estrito: só o que já estava nas contas até o último dia do período
    anterior — aberturas de conta no próprio `period_start` não entram."""
    return _balances_as_of(user, accounts, period_start - timedelta(days=1))


def consolidated_balance_before(user, period_start, account=None):
    """Saldo anterior consolidado (ou de uma conta) no início de `period_start`."""
    if account is not None:
        accounts = [account]
    else:
        accounts = list(FinancialAccount.objects.filter(user=user, is_active=True))
    return sum(balances_before(user, period_start, accounts).values(), ZERO)


def _ungenerated_recurring_competences(user, to_date):
    """(regra, competência) de recorrências ativas ainda não geradas, até to_date.

    A projeção/Pendências os tratam como previstos virtuais: quando a geração
    mensal criar o lançamento, a competência sai daqui (sem duplicar).
    """
    generated = {
        (row["recurring_movement_id"], row["competence_date"])
        for row in FinancialMovement.objects.filter(
            user=user, recurring_movement__isnull=False
        ).values("recurring_movement_id", "competence_date")
    }
    result = []
    rules = RecurringMovement.objects.filter(user=user, is_active=True).select_related(
        "account", "destination_account", "category"
    )
    for rule in rules:
        cursor = date(rule.start_date.year, rule.start_date.month, 1)
        while cursor <= to_date:
            competence = rule.competence_in(cursor.year, cursor.month)
            if competence > to_date:
                break
            if (
                competence >= rule.start_date
                and not (rule.end_date and competence > rule.end_date)
                and (rule.pk, competence) not in generated
            ):
                result.append((rule, competence))
            cursor = date(
                cursor.year + (cursor.month == 12),
                1 if cursor.month == 12 else cursor.month + 1,
                1,
            )
    return result


def _cash_flow_projection(user, accounts, selected_year, selected_month, as_of):
    period_end = date(selected_year + (selected_month == 12), 1 if selected_month == 12 else selected_month + 1, 1)
    end_date = period_end - timedelta(days=1)
    is_projection = period_end > as_of
    reference_date = as_of if is_projection else end_date
    balances = _balances_as_of(user, accounts, reference_date)
    accounts_by_id = {account.pk: account for account in accounts}
    events = []

    if is_projection:
        for movement in FinancialMovement.objects.filter(user=user).exclude(
            status=FinancialMovement.Status.CANCELLED
        ).select_related("account", "destination_account"):
            if movement.status in POSTED_STATUSES and movement.settlement_date:
                event_date = movement.settlement_date
                if event_date <= reference_date:
                    continue
                label = "Liquidação prevista"
            else:
                event_date = movement.due_date or movement.settlement_date or movement.competence_date
                label = "Previsão" if movement.status == FinancialMovement.Status.PLANNED else "Pendente"
                if movement.status in POSTED_STATUSES and not movement.settlement_date:
                    label = "Confirmada · sem data de liquidação"
                if event_date <= reference_date:
                    event_date = reference_date + timedelta(days=1)

            if event_date > end_date:
                continue
            account = accounts_by_id.get(movement.account_id)
            destination = accounts_by_id.get(movement.destination_account_id)
            movement_type = movement.movement_type
            if account and movement_type in (FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.REFUND):
                events.append({"date": event_date, "account": account, "description": movement.description, "label": label, "change": movement.amount})
            elif account and movement_type == FinancialMovement.MovementType.EXPENSE:
                events.append({"date": event_date, "account": account, "description": movement.description, "label": label, "change": -movement.amount})
            elif account and movement_type == FinancialMovement.MovementType.ADJUSTMENT:
                if movement.adjustment_direction == FinancialMovement.AdjustmentDirection.INCREASE:
                    events.append({"date": event_date, "account": account, "description": movement.description, "label": label, "change": movement.amount})
                elif movement.adjustment_direction == FinancialMovement.AdjustmentDirection.DECREASE:
                    events.append({"date": event_date, "account": account, "description": movement.description, "label": label, "change": -movement.amount})
            elif movement_type == FinancialMovement.MovementType.TRANSFER:
                if account:
                    events.append({"date": event_date, "account": account, "description": f"Transferência · {movement.description}", "label": label, "change": -movement.amount})
                if destination:
                    events.append({"date": event_date, "account": destination, "description": f"Transferência · {movement.description}", "label": label, "change": movement.amount})

        for load in PrepaidCardEntry.objects.filter(
            user=user,
            entry_type=PrepaidCardEntry.EntryType.LOAD,
        ).exclude(status=PrepaidCardEntry.Status.CANCELLED).select_related("card", "account"):
            event_date = load.event_date
            if load.status == PrepaidCardEntry.Status.CONFIRMED and event_date <= reference_date:
                continue
            if event_date <= reference_date:
                event_date = reference_date + timedelta(days=1)
            account = accounts_by_id.get(load.account_id)
            if account and event_date <= end_date:
                events.append({
                    "date": event_date,
                    "account": account,
                    "description": f"Recarga · {load.card.name}: {load.description}",
                    "label": "Recarga de cartão pré-pago" if load.status == PrepaidCardEntry.Status.CONFIRMED else "Recarga prevista",
                    "change": -load.amount,
                })

        month_cursor = date(reference_date.year, reference_date.month, 1)
        while month_cursor < period_end:
            for statement in card_statement_snapshot(user, month_cursor.year, month_cursor.month, reference_date):
                if statement.get("is_voided"):
                    continue
                payment = statement.get("payment")
                if payment and not payment.is_cancelled:
                    if payment.paid_date <= reference_date:
                        continue
                    event_date = payment.paid_date
                    account = accounts_by_id.get(payment.account_id)
                    amount = payment.amount
                    label = "Pagamento de fatura agendado"
                else:
                    account = accounts_by_id.get(statement["card"].paying_account_id)
                    amount = statement["balance_due"] if statement["is_closed"] else statement["projected_total"]
                    event_date = statement["due_date"]
                    label = "Fatura projetada" if not statement["is_closed"] else "Fatura fechada · não paga"
                    if event_date <= reference_date:
                        event_date = reference_date + timedelta(days=1)
                if account and amount > ZERO and event_date <= end_date:
                    events.append({
                        "date": event_date,
                        "account": account,
                        "description": f"Fatura · {statement['card'].name}",
                        "label": label,
                        "change": -amount,
                    })
            next_year = month_cursor.year + (month_cursor.month == 12)
            next_month = 1 if month_cursor.month == 12 else month_cursor.month + 1
            month_cursor = date(next_year, next_month, 1)

        # Recorrências ainda não geradas entram como previstas virtuais
        # (mês corrente em diante), sem gravar nada.
        _virtual_from = date(reference_date.year, reference_date.month, 1)
        for rule, competence in _ungenerated_recurring_competences(user, end_date):
            if competence < _virtual_from:
                continue
            event_date = competence if competence > reference_date else reference_date + timedelta(days=1)
            if event_date > end_date:
                continue
            account = accounts_by_id.get(rule.account_id)
            destination = accounts_by_id.get(rule.destination_account_id)
            if rule.movement_type == FinancialMovement.MovementType.INCOME and account:
                events.append({"date": event_date, "account": account, "description": rule.description, "label": "Recorrência prevista", "change": rule.amount})
            elif rule.movement_type == FinancialMovement.MovementType.EXPENSE and account:
                events.append({"date": event_date, "account": account, "description": rule.description, "label": "Recorrência prevista", "change": -rule.amount})
            elif rule.movement_type == FinancialMovement.MovementType.TRANSFER:
                if account:
                    events.append({"date": event_date, "account": account, "description": f"Transferência · {rule.description}", "label": "Recorrência prevista", "change": -rule.amount})
                if destination:
                    events.append({"date": event_date, "account": destination, "description": f"Transferência · {rule.description}", "label": "Recorrência prevista", "change": rule.amount})

    events.sort(key=lambda event: (event["date"], event["account"].name.casefold(), event["description"].casefold()))
    for event in events:
        balances[event["account"].pk] += event["change"]
        event["display_change"] = abs(event["change"])
    rows = [{"account": account, "balance": balances[account.pk]} for account in accounts]
    return {
        "rows": rows,
        "total": sum((row["balance"] for row in rows), ZERO),
        "events": events,
        "is_projection": is_projection,
        "through_date": end_date,
    }


def dashboard_snapshot(user, year, month, as_of=None):
    as_of = as_of or timezone.localdate()
    period_start = date(year, month, 1)
    period_end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)

    posted = FinancialMovement.objects.filter(user=user, status__in=POSTED_STATUSES)
    monthly = posted.filter(competence_date__gte=period_start, competence_date__lt=period_end)

    income = _total(monthly.filter(movement_type=FinancialMovement.MovementType.INCOME))
    gross_expenses = _total(monthly.filter(movement_type=FinancialMovement.MovementType.EXPENSE))
    card_expenses = _total(CardTransaction.objects.filter(
        user=user,
        status=CardTransaction.Status.CONFIRMED,
        purchase_date__gte=period_start,
        purchase_date__lt=period_end,
    ))
    prepaid_expenses = _total(PrepaidCardEntry.objects.filter(
        user=user,
        entry_type=PrepaidCardEntry.EntryType.PURCHASE,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__gte=period_start,
        event_date__lt=period_end,
    ))
    gross_expenses += card_expenses + prepaid_expenses
    refunds = _total(monthly.filter(movement_type=FinancialMovement.MovementType.REFUND))
    net_expenses = gross_expenses - refunds

    accounts = list(FinancialAccount.objects.filter(user=user, is_active=True).order_by("name"))
    balances = _balances_as_of(user, accounts, as_of)
    previous_as_of = period_start - timedelta(days=1)
    previous_balances = balances_before(user, period_start, accounts)
    previous_balance = sum(previous_balances.values(), ZERO)

    account_rows = [
        {"account": account, "balance": balances[account.pk], "previous_balance": previous_balances[account.pk]}
        for account in accounts
    ]
    consolidated_balance = sum((row["balance"] for row in account_rows), ZERO)
    projection = _cash_flow_projection(user, accounts, year, month, as_of)
    current_balances = {row["account"].pk: row["balance"] for row in account_rows}
    for row in projection["rows"]:
        row["current_balance"] = current_balances[row["account"].pk]
        row["previous_balance"] = previous_balances[row["account"].pk]

    # Agrupamento por tipo de conta para a Visão do mês: um grupo por tipo
    # presente entre as contas ativas, com subtotais anterior/atual/projetado.
    # O consolidado continua sendo a soma de todos os grupos.
    account_groups = []
    for type_value, type_label in FinancialAccount.AccountType.choices:
        rows = [row for row in projection["rows"] if row["account"].account_type == type_value]
        if not rows:
            continue
        account_groups.append({
            "account_type": type_value,
            "label": type_label,
            "rows": rows,
            "count": len(rows),
            "previous_balance": sum((row["previous_balance"] for row in rows), ZERO),
            "current_balance": sum((row["current_balance"] for row in rows), ZERO),
            "projected_balance": sum((row["balance"] for row in rows), ZERO),
        })

    # Separação do fluxo do mês por tipo de conta (linhas dos cards do topo).
    # Receitas/despesas de movimentações vão pelo tipo da conta do lançamento
    # (estornos reduzem a despesa do mesmo tipo); compras de cartão de crédito
    # e consumo de pré-pago não têm conta bancária e formam o bucket "cards";
    # movimentação sem conta fica em "no_account".
    bucket_labels = {value: label for value, label in FinancialAccount.AccountType.choices}
    bucket_labels["cards"] = "Cartões"
    bucket_labels["no_account"] = "Sem conta"
    bucket_order = [value for value, _label in FinancialAccount.AccountType.choices] + ["cards", "no_account"]
    income_by_bucket = {bucket: ZERO for bucket in bucket_order}
    expense_by_bucket = {bucket: ZERO for bucket in bucket_order}
    flow_rows = (
        monthly.filter(movement_type__in=(
            FinancialMovement.MovementType.INCOME,
            FinancialMovement.MovementType.EXPENSE,
            FinancialMovement.MovementType.REFUND,
        ))
        .values("account__account_type", "movement_type")
        .annotate(total=Sum("amount"))
    )
    for flow_row in flow_rows:
        bucket = flow_row["account__account_type"] or "no_account"
        if bucket not in income_by_bucket:
            bucket = "no_account"
        amount = flow_row["total"] or ZERO
        if flow_row["movement_type"] == FinancialMovement.MovementType.INCOME:
            income_by_bucket[bucket] += amount
        elif flow_row["movement_type"] == FinancialMovement.MovementType.EXPENSE:
            expense_by_bucket[bucket] += amount
        else:  # REFUND reduz a despesa líquida do mesmo tipo de conta.
            expense_by_bucket[bucket] -= amount
    expense_by_bucket["cards"] += card_expenses + prepaid_expenses

    def _flow_breakdown(amounts, visible_buckets=None):
        rows = []
        for bucket in bucket_order:
            if visible_buckets is not None and bucket not in visible_buckets:
                continue
            amount = amounts.get(bucket, ZERO)
            if visible_buckets is None and amount == ZERO:
                continue
            rows.append({"bucket": bucket, "label": bucket_labels[bucket], "amount": amount})
        return rows

    result_by_bucket = {
        bucket: income_by_bucket[bucket] - expense_by_bucket[bucket] for bucket in bucket_order
    }
    result_visible = {
        bucket for bucket in bucket_order
        if income_by_bucket[bucket] != ZERO or expense_by_bucket[bucket] != ZERO
    }
    income_breakdown = _flow_breakdown(income_by_bucket)
    expenses_breakdown = _flow_breakdown(expense_by_bucket)
    result_breakdown = _flow_breakdown(result_by_bucket, result_visible)

    # Fluxo do mês de cada grupo de contas (cards separados por tipo no topo)
    # e dos buckets sem conta bancária própria (cartões / sem conta).
    for group in account_groups:
        bucket = group["account_type"]
        group["income"] = income_by_bucket.get(bucket, ZERO)
        group["expenses"] = expense_by_bucket.get(bucket, ZERO)
        group["result"] = result_by_bucket.get(bucket, ZERO)

    def _bucket_flow(bucket):
        return {
            "bucket": bucket,
            "label": bucket_labels[bucket],
            "income": income_by_bucket.get(bucket, ZERO),
            "expenses": expense_by_bucket.get(bucket, ZERO),
            "result": result_by_bucket.get(bucket, ZERO),
            "visible": (
                income_by_bucket.get(bucket, ZERO) != ZERO
                or expense_by_bucket.get(bucket, ZERO) != ZERO
            ),
        }

    cards_flow = _bucket_flow("cards")
    no_account_flow = _bucket_flow("no_account")

    # Cartões separados na Visão do mês: crédito por cartão com fatura
    # vencendo no mês exibido (mesma regra da tela de Faturas: compras até o
    # fechamento da fatura; compra após o fechamento entra na fatura seguinte,
    # nunca na já fechada); pré-pago por cartão com o saldo atual.
    credit_card_flows = []
    for _statement in card_statement_snapshot(user, year, month, as_of):
        if _statement["is_voided"]:
            continue
        _expenses = _statement["realized"]
        if _expenses == ZERO:
            continue
        credit_card_flows.append({
            "card_id": _statement["card"].pk,
            "card_name": _statement["card"].name,
            "expenses": _expenses,
            "result": -_expenses,
        })
    credit_card_flows.sort(key=lambda flow: flow["card_name"].casefold())

    _prepaid_expenses_by_card = {
        row["card_id"]: row["total"] or ZERO
        for row in PrepaidCardEntry.objects.filter(
            user=user,
            entry_type=PrepaidCardEntry.EntryType.PURCHASE,
            status=PrepaidCardEntry.Status.CONFIRMED,
            event_date__gte=period_start,
            event_date__lt=period_end,
        ).values("card_id").annotate(total=Sum("amount"))
    }
    credit_cards_result = sum((flow["result"] for flow in credit_card_flows), ZERO)

    prepaid_card_flows = []
    for _card in PaymentCard.objects.filter(
        user=user, is_active=True, card_type=PaymentCard.CardType.PREPAID
    ).order_by("name"):
        _balance = prepaid_card_balance(_card, as_of)
        _expenses = _prepaid_expenses_by_card.get(_card.pk, ZERO)
        if _balance == ZERO and _expenses == ZERO:
            continue
        prepaid_card_flows.append({
            "card": _card,
            "card_name": _card.name,
            "balance": _balance,
            "expenses": _expenses,
            "result": -_expenses,
        })

    missing_settlement_movements = posted.filter(
        settlement_date__isnull=True,
    ).exclude(
        movement_type=FinancialMovement.MovementType.ADJUSTMENT,
        adjustment_direction__isnull=True,
    )
    missing_settlement_count = missing_settlement_movements.count()
    missing_settlement_rows = list(
        missing_settlement_movements.select_related("account").order_by("-competence_date", "-created_at")[:5]
    )
    # Só ajustes legados sem direção ficam fora do saldo e precisam de conferência.
    adjustment_movements = posted.filter(
        movement_type=FinancialMovement.MovementType.ADJUSTMENT,
        adjustment_direction__isnull=True,
    )
    adjustment_count = adjustment_movements.count()
    adjustment_rows = list(adjustment_movements.select_related("account").order_by("-competence_date", "-created_at")[:5])

    month_labels = [
        "janeiro", "fevereiro", "março", "abril", "maio", "junho",
        "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
    ]
    return {
        "period_year": year,
        "period_month": month,
        "period_label": f"{month_labels[month - 1]} de {year}",
        "months": [(number, label.title()) for number, label in enumerate(month_labels, start=1)],
        "years": range(2025, max(as_of.year + 2, year + 1)),
        "income": income,
        "income_breakdown": income_breakdown,
        "expenses": net_expenses,
        "expenses_breakdown": expenses_breakdown,
        "refunds": refunds,
        "result": income - net_expenses,
        "result_breakdown": result_breakdown,
        "cards_flow": cards_flow,
        "credit_card_flows": credit_card_flows,
        "credit_cards_result": credit_cards_result,
        "prepaid_card_flows": prepaid_card_flows,
        "no_account_flow": no_account_flow,
        "account_rows": account_rows,
        "account_groups": account_groups,
        "account_count": len(accounts),
        "consolidated_balance": consolidated_balance,
        "previous_balance": previous_balance,
        "previous_as_of": previous_as_of,
        "projection_rows": projection["rows"],
        "negative_projection_rows": [row for row in projection["rows"] if row["balance"] < ZERO],
        "projected_consolidated_balance": projection["total"],
        "projection_events": projection["events"],
        "is_projection": projection["is_projection"],
        "projection_through_date": projection["through_date"],
        "missing_settlement_count": missing_settlement_count,
        "missing_settlement_rows": missing_settlement_rows,
        "adjustment_count": adjustment_count,
        "adjustment_rows": adjustment_rows,
        "as_of": as_of,
    }


def monthly_budget_snapshot(user, year, month, as_of=None):
    as_of = as_of or timezone.localdate()
    budgets = list(
        MonthlyBudget.objects.filter(user=user, year=year, month=month)
        .select_related("category")
        .order_by("category__kind", "category__name")
    )
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    actuals = {}
    actual_movements = FinancialMovement.objects.filter(
        user=user,
        status__in=POSTED_STATUSES,
        competence_date__gte=start,
        competence_date__lt=end,
    ).values("category_id", "movement_type").annotate(total=Sum("amount"))
    for item in actual_movements:
        if item["category_id"]:
            actuals[(item["category_id"], item["movement_type"])] = item["total"] or ZERO
    actual_card_expenses = CardTransaction.objects.filter(
        user=user,
        status=CardTransaction.Status.CONFIRMED,
        purchase_date__gte=start,
        purchase_date__lt=end,
    ).values("category_id").annotate(total=Sum("amount"))
    for item in actual_card_expenses:
        if item["category_id"]:
            key = (item["category_id"], FinancialMovement.MovementType.EXPENSE)
            actuals[key] = actuals.get(key, ZERO) + (item["total"] or ZERO)
    prepaid_expenses = PrepaidCardEntry.objects.filter(
        user=user,
        entry_type=PrepaidCardEntry.EntryType.PURCHASE,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__gte=start,
        event_date__lt=end,
    ).values("category_id").annotate(total=Sum("amount"))
    for item in prepaid_expenses:
        if item["category_id"]:
            key = (item["category_id"], FinancialMovement.MovementType.EXPENSE)
            actuals[key] = actuals.get(key, ZERO) + (item["total"] or ZERO)

    # Compras previstas no cartão neste mês, por categoria: decide o destino do
    # botão "Lançar realizado" do orçamento (cartão x movimentação bancária).
    planned_card_by_category = {}
    planned_card_txs = CardTransaction.objects.filter(
        user=user,
        status=CardTransaction.Status.PLANNED,
        purchase_date__gte=start,
        purchase_date__lt=end,
    ).values("category_id", "purchase_plan_id", "id", "card__name", "card_id", "description", "amount", "purchase_date")
    for item in planned_card_txs:
        entry = planned_card_by_category.setdefault(
            item["category_id"], {"plan_ids": set(), "tx_ids": [], "card_names": set(), "txs": []}
        )
        if item["purchase_plan_id"]:
            entry["plan_ids"].add(item["purchase_plan_id"])
        entry["tx_ids"].append(item["id"])
        entry["txs"].append(item)
        if item["card__name"]:
            entry["card_names"].add(item["card__name"])

    # Destino usual de cada categoria (conta x cartão), para a coluna
    # "Onde é lançado" e para o modal de confirmação do botão de realizado.
    from collections import Counter

    def _destinations(rows):
        grouped = {}
        for item in rows:
            grouped.setdefault(item["category_id"], Counter())[item["key"]] += 1
        return grouped

    row_category_ids = {b.category_id for b in budgets}
    planned_movements = FinancialMovement.objects.filter(
        user=user,
        status__in=(FinancialMovement.Status.PLANNED, FinancialMovement.Status.PENDING),
        competence_date__gte=start,
        competence_date__lt=end,
        category_id__in=row_category_ids,
        account__isnull=False,
    ).values("category_id", "account_id", "account__name")
    planned_mov_dest = _destinations(
        {"category_id": r["category_id"], "key": (r["account_id"], r["account__name"])} for r in planned_movements
    )
    # shortcut: destino usual olha só os últimos 180 dias (volume pessoal),
    # quando o histórico crescer a ponto de pesar, agregar no banco.
    _history_since = start - timedelta(days=180)
    hist_movements = FinancialMovement.objects.filter(
        user=user, category_id__in=row_category_ids, account__isnull=False,
        competence_date__gte=_history_since,
    ).values("category_id", "account_id", "account__name")
    hist_mov_dest = _destinations(
        {"category_id": r["category_id"], "key": (r["account_id"], r["account__name"])} for r in hist_movements
    )
    # Estado já realizado neste mês por categoria (para o botão liga/desliga):
    # compras confirmadas (via parcelas) e movimentações lançadas pelo orçamento.
    confirmed_card_txs = CardTransaction.objects.filter(
        user=user,
        status=CardTransaction.Status.CONFIRMED,
        purchase_date__gte=start,
        purchase_date__lt=end,
        category_id__in=row_category_ids,
    ).values("category_id", "purchase_plan_id", "id", "description", "amount", "purchase_date", "card__name")
    realized_card_by_category = {}
    for item in confirmed_card_txs:
        entry = realized_card_by_category.setdefault(
            item["category_id"], {"plan_ids": set(), "txs": []}
        )
        if item["purchase_plan_id"]:
            entry["plan_ids"].add(item["purchase_plan_id"])
        entry["txs"].append(item)
    budget_launch_movements = (
        FinancialMovement.objects.filter(
            user=user,
            external_source="budget_launch",
            status=FinancialMovement.Status.CONFIRMED,
            competence_date__gte=start,
            competence_date__lt=end,
            category_id__in=row_category_ids,
        )
        .select_related("account")
        .order_by("-created_at")
    )
    realized_account_by_category = {}
    for movement in budget_launch_movements:
        realized_account_by_category.setdefault(movement.category_id, movement)

    hist_cards = CardTransaction.objects.filter(
        user=user, category_id__in=row_category_ids, purchase_date__gte=_history_since,
    ).values("category_id", "card__name", "card_id")
    hist_card_dest = _destinations(
        {"category_id": r["category_id"], "key": (r["card_id"], r["card__name"])}
        for r in hist_cards if r["card__name"]
    )

    rows = []
    planned_income = actual_income = planned_expenses = actual_expenses = ZERO
    explicit_category_ids = {budget.category_id for budget in budgets}
    active_recurring = []
    for recurrence in MonthlyBudgetRecurrence.objects.filter(user=user).select_related("category"):
        recurrence_start = (recurrence.start_year, recurrence.start_month)
        recurrence_end = (recurrence.end_year, recurrence.end_month) if recurrence.end_year and recurrence.end_month else None
        if recurrence_start <= (year, month) and (recurrence_end is None or (year, month) <= recurrence_end):
            if recurrence.category_id not in explicit_category_ids:
                active_recurring.append(recurrence)

    all_lines = [(budget, "monthly") for budget in budgets]
    all_lines.extend((recurrence, "recurring") for recurrence in active_recurring)
    all_lines.sort(key=lambda item: (item[0].category.kind, item[0].category.name.casefold()))

    for budget, source in all_lines:
        category = budget.category
        if category.kind == "income":
            actual = actuals.get((category.pk, FinancialMovement.MovementType.INCOME), ZERO)
            difference = actual - budget.amount
            planned_income += budget.amount
            actual_income += actual
        else:
            gross_expense = actuals.get((category.pk, FinancialMovement.MovementType.EXPENSE), ZERO)
            refunds = actuals.get((category.pk, FinancialMovement.MovementType.REFUND), ZERO)
            actual = gross_expense - refunds
            difference = budget.amount - actual
            planned_expenses += budget.amount
            actual_expenses += actual
        planned_card = planned_card_by_category.get(
            category.pk, {"plan_ids": set(), "tx_ids": [], "card_names": set(), "txs": []}
        )
        planned_card_summary = None
        planned_card_id = None
        planned_card_amount = None
        planned_card_date = None
        planned_card_description = None
        if len(planned_card["plan_ids"]) == 1 or (
            not planned_card["plan_ids"] and len(planned_card["tx_ids"]) == 1
        ):
            first_tx = planned_card["txs"][0] if planned_card["txs"] else None
            if first_tx:
                planned_card_id = first_tx["card_id"]
                planned_card_amount = sum((t["amount"] for t in planned_card["txs"]), ZERO)
                planned_card_date = first_tx["purchase_date"]
                planned_card_description = first_tx["description"]
                planned_card_summary = (
                    f"{first_tx['description']} · R$ {first_tx['amount']} · "
                    f"Cartão {first_tx['card__name']} · {first_tx['purchase_date']}"
                )
        # Destino do lançamento realizado: cartão (compra prevista no mês) >
        # conta dos previstos do mês > destino histórico mais frequente da categoria.
        if planned_card["tx_ids"]:
            destination = {
                "type": "card",
                "label": "Cartão " + ", ".join(sorted(planned_card["card_names"])),
                "account_id": None,
                "card_id": planned_card_id,
            }
        elif category.pk in planned_mov_dest:
            (acc_id, acc_name), _ = planned_mov_dest[category.pk].most_common(1)[0]
            destination = {"type": "account", "label": acc_name, "account_id": acc_id, "card_id": None}
        elif category.pk in hist_card_dest and (
            category.pk not in hist_mov_dest
            or sum(hist_card_dest[category.pk].values()) >= sum(hist_mov_dest[category.pk].values())
        ):
            (hist_card_id, card_name), _ = hist_card_dest[category.pk].most_common(1)[0]
            destination = {"type": "card", "label": f"Cartão {card_name}", "account_id": None, "card_id": hist_card_id}
        elif category.pk in hist_mov_dest:
            (acc_id, acc_name), _ = hist_mov_dest[category.pk].most_common(1)[0]
            destination = {"type": "account", "label": acc_name, "account_id": acc_id, "card_id": None}
        else:
            destination = {"type": "none", "label": "—", "account_id": None, "card_id": None}
        rows.append({
            "budget": budget,
            "source": source,
            "actual": actual,
            "difference": difference,
            "planned_card_purchase_id": (
                next(iter(planned_card["plan_ids"])) if len(planned_card["plan_ids"]) == 1 else None
            ),
            "planned_card_transaction_id": (
                planned_card["tx_ids"][0]
                if not planned_card["plan_ids"] and len(planned_card["tx_ids"]) == 1
                else None
            ),
            "planned_card_count": len(planned_card["plan_ids"]) or len(planned_card["tx_ids"]),
            "planned_card_summary": planned_card_summary,
            "planned_card_id": planned_card_id,
            "planned_card_amount": planned_card_amount,
            "planned_card_date": planned_card_date,
            "planned_card_description": planned_card_description,
            "launch_destination": destination,
            "realized_card_purchase_id": (
                next(iter(realized_card_by_category[category.pk]["plan_ids"]))
                if len(realized_card_by_category.get(category.pk, {}).get("plan_ids", set())) == 1
                else None
            ),
            "realized_card_transaction_id": (
                realized_card_by_category[category.pk]["txs"][0]["id"]
                if category.pk in realized_card_by_category
                and not realized_card_by_category[category.pk]["plan_ids"]
                and len(realized_card_by_category[category.pk]["txs"]) == 1
                else None
            ),
            "realized_card_summary": (
                (
                    lambda tx: (
                        f"{tx['description']} · R$ {tx['amount']} · "
                        f"Cartão {tx['card__name']} · {tx['purchase_date']}"
                    )
                )(realized_card_by_category[category.pk]["txs"][0])
                if category.pk in realized_card_by_category and realized_card_by_category[category.pk]["txs"]
                else None
            ),
            "realized_account_movement": realized_account_by_category.get(category.pk),
            "realized_account_movement_id": (
                realized_account_by_category[category.pk].pk
                if category.pk in realized_account_by_category
                else None
            ),
        })

    previous_as_of = start - timedelta(days=1)
    budget_accounts = list(FinancialAccount.objects.filter(user=user, is_active=True))
    previous_balance = sum(balances_before(user, start, budget_accounts).values(), ZERO)
    planned_balance = previous_balance + planned_income - planned_expenses

    return {
        "rows": rows,
        "period_year": year,
        "period_month": month,
        "period_label": f"{month:02d}/{year}",
        "years": range(2025, max(as_of.year + 2, year + 1)),
        "months": [
            (1, "Janeiro"), (2, "Fevereiro"), (3, "Março"), (4, "Abril"),
            (5, "Maio"), (6, "Junho"), (7, "Julho"), (8, "Agosto"),
            (9, "Setembro"), (10, "Outubro"), (11, "Novembro"), (12, "Dezembro"),
        ],
        "planned_income": planned_income,
        "actual_income": actual_income,
        "income_difference": actual_income - planned_income,
        "planned_expenses": planned_expenses,
        "actual_expenses": actual_expenses,
        "expense_difference": planned_expenses - actual_expenses,
        "previous_balance": previous_balance,
        "previous_as_of": previous_as_of,
        "planned_balance": planned_balance,
        "period_open": (year, month) >= (as_of.year, as_of.month),
        "as_of": as_of,
    }


def financial_report_snapshot(user, year, month):
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    expenses = {}
    incomes = {}

    movement_totals = FinancialMovement.objects.filter(
        user=user,
        status__in=POSTED_STATUSES,
        competence_date__gte=start,
        competence_date__lt=end,
        movement_type__in=(
            FinancialMovement.MovementType.INCOME,
            FinancialMovement.MovementType.EXPENSE,
            FinancialMovement.MovementType.REFUND,
        ),
    ).values("category_id", "category__name", "movement_type").annotate(total=Sum("amount"))
    for item in movement_totals:
        category_id = item["category_id"]
        category = {
            "id": category_id,
            "name": item["category__name"] or "Sem categoria",
        }
        amount = item["total"] or ZERO
        if item["movement_type"] == FinancialMovement.MovementType.INCOME:
            row = incomes.setdefault(category_id, {"category": category, "amount": ZERO})
            row["amount"] += amount
        else:
            row = expenses.setdefault(category_id, {"category": category, "amount": ZERO})
            if item["movement_type"] == FinancialMovement.MovementType.REFUND:
                row["amount"] -= amount
            else:
                row["amount"] += amount

    card_totals = CardTransaction.objects.filter(
        user=user,
        status=CardTransaction.Status.CONFIRMED,
        purchase_date__gte=start,
        purchase_date__lt=end,
    ).values("category_id", "category__name").annotate(total=Sum("amount"))
    for item in card_totals:
        row = expenses.setdefault(item["category_id"], {
            "category": {"id": item["category_id"], "name": item["category__name"]},
            "amount": ZERO,
        })
        row["amount"] += item["total"] or ZERO

    prepaid_totals = PrepaidCardEntry.objects.filter(
        user=user,
        entry_type=PrepaidCardEntry.EntryType.PURCHASE,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__gte=start,
        event_date__lt=end,
    ).values("category_id", "category__name").annotate(total=Sum("amount"))
    for item in prepaid_totals:
        row = expenses.setdefault(item["category_id"], {
            "category": {"id": item["category_id"], "name": item["category__name"]},
            "amount": ZERO,
        })
        row["amount"] += item["total"] or ZERO

    expense_rows = sorted((row for row in expenses.values() if row["amount"]), key=lambda row: (-row["amount"], row["category"]["name"].casefold()))
    income_rows = sorted((row for row in incomes.values() if row["amount"]), key=lambda row: (-row["amount"], row["category"]["name"].casefold()))
    total_expenses = sum((row["amount"] for row in expense_rows), ZERO)
    total_income = sum((row["amount"] for row in income_rows), ZERO)
    max_category_expense = max([row["amount"] for row in expense_rows] + [ZERO])
    max_category_income = max([row["amount"] for row in income_rows] + [ZERO])
    for row in expense_rows:
        row["width"] = int(max(row["amount"], ZERO) * 100 / max_category_expense) if max_category_expense else 0
    for row in income_rows:
        row["width"] = int(row["amount"] * 100 / max_category_income) if max_category_income else 0

    month_labels = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")
    trend = []
    cursor = date(year, month, 1)
    for _ in range(5):
        cursor = date(cursor.year - (cursor.month == 1), 12 if cursor.month == 1 else cursor.month - 1, 1)
    for _ in range(6):
        cursor_end = date(cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1)
        period = FinancialMovement.objects.filter(
            user=user,
            status__in=POSTED_STATUSES,
            competence_date__gte=cursor,
            competence_date__lt=cursor_end,
        )
        income_amount = _total(period.filter(movement_type=FinancialMovement.MovementType.INCOME))
        expense_amount = _total(period.filter(movement_type=FinancialMovement.MovementType.EXPENSE))
        expense_amount += _total(CardTransaction.objects.filter(
            user=user, status=CardTransaction.Status.CONFIRMED,
            purchase_date__gte=cursor, purchase_date__lt=cursor_end,
        ))
        expense_amount += _total(PrepaidCardEntry.objects.filter(
            user=user, entry_type=PrepaidCardEntry.EntryType.PURCHASE,
            status=PrepaidCardEntry.Status.CONFIRMED,
            event_date__gte=cursor, event_date__lt=cursor_end,
        ))
        expense_amount -= _total(period.filter(movement_type=FinancialMovement.MovementType.REFUND))
        trend.append({"year": cursor.year, "month": cursor.month, "label": f"{month_labels[cursor.month - 1]} {str(cursor.year)[-2:]}", "income": income_amount, "expenses": expense_amount})
        cursor = cursor_end

    maximum = max([max(item["income"], ZERO) for item in trend] + [max(item["expenses"], ZERO) for item in trend] + [ZERO])
    for item in trend:
        item["income_width"] = int(item["income"] * 100 / maximum) if maximum else 0
        item["expense_width"] = int(item["expenses"] * 100 / maximum) if maximum else 0

    return {
        "period_year": year,
        "period_month": month,
        "period_label": f"{month:02d}/{year}",
        "years": range(2025, max(timezone.localdate().year + 2, year + 1)),
        "months": [
            (1, "Janeiro"), (2, "Fevereiro"), (3, "Março"), (4, "Abril"),
            (5, "Maio"), (6, "Junho"), (7, "Julho"), (8, "Agosto"),
            (9, "Setembro"), (10, "Outubro"), (11, "Novembro"), (12, "Dezembro"),
        ],
        "expense_rows": expense_rows,
        "income_rows": income_rows,
        "total_expenses": total_expenses,
        "total_income": total_income,
        "net_result": total_income - total_expenses,
        "trend": trend,
    }


def _movement_direction(movement_type, adjustment_direction=None):
    if movement_type in (FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.REFUND):
        return "in"
    if movement_type == FinancialMovement.MovementType.ADJUSTMENT:
        if adjustment_direction == FinancialMovement.AdjustmentDirection.INCREASE:
            return "in"
        if adjustment_direction == FinancialMovement.AdjustmentDirection.DECREASE:
            return "out"
        return "neutral"
    return "out"


def _alert_for(entry_date, as_of):
    if entry_date < as_of:
        return "overdue", "Vencido"
    if entry_date <= as_of + timedelta(days=7):
        return "due_7", "Vence em até 7 dias"
    if entry_date <= as_of + timedelta(days=30):
        return "due_30", "Vence em até 30 dias"
    return "scheduled", "Programado"


def _obligation_entry(kind, kind_label, title, entry_date, amount, direction, status_label, subtitle, url, as_of, alert=None):
    if alert is None:
        alert = _alert_for(entry_date, as_of)
    return {
        "kind": kind,
        "kind_label": kind_label,
        "title": title,
        "subtitle": subtitle,
        "date": entry_date,
        "amount": amount,
        "direction": direction,
        "status_label": status_label,
        "alert": alert[0],
        "alert_label": alert[1],
        "overdue": entry_date < as_of,
        "url": url,
    }


def _pending_entries(user, as_of, horizon):
    """Itens operacionais pendentes (sem os alertas agregados de orçamento/projeção)."""
    entries = []

    def movement_subtitle(movement):
        parts = []
        if movement.movement_type == FinancialMovement.MovementType.TRANSFER:
            parts.append(f"{movement.account.name if movement.account_id else '—'} → {movement.destination_account.name if movement.destination_account_id else '—'}")
        elif movement.account_id:
            parts.append(movement.account.name)
        if movement.category_id:
            parts.append(movement.category.name)
        return " · ".join(parts)

    planned = (
        FinancialMovement.objects.filter(
            user=user,
            status__in=(FinancialMovement.Status.PLANNED, FinancialMovement.Status.PENDING),
        )
        .exclude(debt_payment__isnull=False)
        .exclude(goal_contribution__isnull=False)
        .select_related("account", "category", "destination_account")
    )
    for movement in planned:
        entry_date = movement.due_date or movement.settlement_date or movement.competence_date
        if entry_date > horizon:
            continue
        entries.append(_obligation_entry(
            "movement", movement.get_movement_type_display(), movement.description, entry_date,
            movement.amount, _movement_direction(movement.movement_type, movement.adjustment_direction),
            movement.get_status_display(), movement_subtitle(movement),
            reverse("movement_edit", args=[movement.pk]), as_of,
        ))

    for rule, competence in _ungenerated_recurring_competences(user, horizon):
        subtitle_parts = []
        if rule.movement_type == FinancialMovement.MovementType.TRANSFER:
            subtitle_parts.append(
                f"{rule.account.name if rule.account_id else '—'} → "
                f"{rule.destination_account.name if rule.destination_account_id else '—'}"
            )
        elif rule.account_id:
            subtitle_parts.append(rule.account.name)
        if rule.category_id:
            subtitle_parts.append(rule.category.name)
        entries.append(_obligation_entry(
            "recurring", rule.get_movement_type_display(), rule.description, competence,
            rule.amount, _movement_direction(rule.movement_type, None),
            "Prevista", " · ".join(subtitle_parts),
            reverse("recurring_edit", args=[rule.pk]), as_of,
        ))

    unsettled = (
        FinancialMovement.objects.filter(
            user=user,
            status__in=POSTED_STATUSES,
            settlement_date__isnull=True,
        )
        .exclude(movement_type=FinancialMovement.MovementType.ADJUSTMENT, adjustment_direction__isnull=True)
        .exclude(debt_payment__isnull=False)
        .exclude(goal_contribution__isnull=False)
        .select_related("account", "category", "destination_account")
    )
    for movement in unsettled:
        entry_date = movement.due_date or movement.competence_date
        if entry_date > horizon:
            continue
        entries.append(_obligation_entry(
            "unsettled", "Sem liquidação", movement.description, entry_date,
            movement.amount, _movement_direction(movement.movement_type, movement.adjustment_direction),
            movement.get_status_display(), movement_subtitle(movement),
            reverse("movement_edit", args=[movement.pk]), as_of,
        ))

    invoices = (
        CardInvoice.objects.filter(user=user, is_cancelled=False, due_date__lte=horizon)
        .exclude(payment__isnull=False, payment__is_cancelled=False)
        .select_related("card", "card__paying_account")
    )
    for invoice in invoices:
        entries.append(_obligation_entry(
            "invoice", "Fatura do cartão", f"Fatura · {invoice.card.name}", invoice.due_date,
            invoice.amount, "out", "Fechada · não paga",
            invoice.card.paying_account.name if invoice.card.paying_account_id else "Sem conta pagadora",
            f"{reverse('card_invoice_list')}?mes={invoice.due_date.month}&ano={invoice.due_date.year}", as_of,
        ))

    debt_payments = (
        DebtPayment.objects.filter(user=user, status=DebtPayment.Status.PLANNED, date__lte=horizon)
        .select_related("debt", "account")
    )
    for payment in debt_payments:
        entries.append(_obligation_entry(
            "debt_payment", "Pagamento de dívida", f"Parcela · {payment.debt.name}", payment.date,
            payment.amount, "out", payment.get_status_display(),
            f"{payment.debt.creditor} · {payment.account.name}",
            reverse("debt_payment_edit", args=[payment.pk]), as_of,
        ))

    contributions = (
        GoalContribution.objects.filter(user=user, status=GoalContribution.Status.PLANNED, date__lte=horizon)
        .select_related("goal", "source_account")
    )
    for contribution in contributions:
        is_deposit = contribution.direction == GoalContribution.Direction.DEPOSIT
        entries.append(_obligation_entry(
            "goal_contribution", "Aporte de objetivo" if is_deposit else "Retirada de objetivo",
            f"{'Aporte' if is_deposit else 'Retirada'} · {contribution.goal.name}", contribution.date,
            contribution.amount, "out" if is_deposit else "in",
            contribution.get_status_display(), contribution.source_account.name,
            reverse("goal_contribution_edit", args=[contribution.pk]), as_of,
        ))

    imports = CsvImportBatch.objects.filter(user=user).exclude(
        status=CsvImportBatch.Status.IMPORTED
    ).select_related("account")
    for batch in imports:
        entries.append(_obligation_entry(
            "import_review", "Importação para revisar", batch.file_name, batch.created_at.date(),
            Decimal(batch.row_count), "neutral", batch.get_status_display(),
            f"{batch.account.name} · {batch.row_count} linha{'s' if batch.row_count != 1 else ''}",
            reverse("csv_import_map", args=[batch.pk]), as_of,
            alert=("review", "Aguardando revisão"),
        ))

    return entries


def _budget_alert_entries(user, as_of):
    entries = []
    snapshot = monthly_budget_snapshot(user, as_of.year, as_of.month, as_of)
    month_end = date(as_of.year + (as_of.month == 12), 1 if as_of.month == 12 else as_of.month + 1, 1) - timedelta(days=1)
    for row in snapshot["rows"]:
        budget = row["budget"]
        if budget.category.kind != "expense":
            continue
        if row["actual"] > budget.amount and budget.amount > ZERO:
            percent = int(row["actual"] * 100 / budget.amount)
            entries.append(_obligation_entry(
                "budget_over", "Orçamento estourado", budget.category.name, month_end,
                row["actual"] - budget.amount, "out", f"Acima de 100% ({percent}%)",
                f"Planejado: R$ {budget.amount} · Realizado: R$ {row['actual']}",
                f"{reverse('budget_list')}?mes={as_of.month}&ano={as_of.year}", as_of,
                alert=("budget", "Orçamento acima de 100%"),
            ))
    return entries


def _negative_projection_entries(user, as_of, horizon):
    entries = []
    snapshot = dashboard_snapshot(user, horizon.year, horizon.month, as_of)
    for row in snapshot["negative_projection_rows"]:
        account = row["account"]
        entries.append(_obligation_entry(
            "negative_projection", "Saldo projetado negativo", account.name,
            snapshot["projection_through_date"], abs(row["balance"]), "out",
            "Saldo projetado abaixo de zero", account.get_account_type_display(),
            f"{reverse('dashboard')}?mes={horizon.month}&ano={horizon.year}", as_of,
            alert=("negative", "Saldo projetado negativo"),
        ))
    return entries


def _clamp_days(days):
    try:
        days = int(days)
    except (TypeError, ValueError):
        return 30
    return max(1, min(days, 365))


def upcoming_obligations(user, as_of=None, days=30):
    as_of = as_of or timezone.localdate()
    days = _clamp_days(days)
    horizon = as_of + timedelta(days=days)

    entries = _pending_entries(user, as_of, horizon)
    entries.extend(_budget_alert_entries(user, as_of))
    entries.extend(_negative_projection_entries(user, as_of, horizon))
    entries.sort(key=lambda entry: (entry["date"], entry["title"].casefold()))

    operational = [e for e in entries if e["kind"] not in ("budget_over", "negative_projection")]
    overdue = [e for e in entries if e["alert"] == "overdue"]
    return {
        "entries": entries,
        "as_of": as_of,
        "days": days,
        "horizon": horizon,
        "count": len(entries),
        "overdue_count": len(overdue),
        "due_7_count": sum(1 for e in entries if e["alert"] == "due_7"),
        "payable_total": sum((e["amount"] for e in operational if e["direction"] == "out"), ZERO),
        "overdue_total": sum((e["amount"] for e in overdue if e["direction"] == "out"), ZERO),
        "receivable_total": sum((e["amount"] for e in operational if e["direction"] == "in"), ZERO),
    }


def pending_summary(user, as_of=None, days=30):
    """Contador leve para menu/painel (sem os snapshots agregados de alerta)."""
    as_of = as_of or timezone.localdate()
    days = _clamp_days(days)
    # Cache curto só em produção: o badge aparece em toda página autenticada.
    cache_key = None
    if not settings.TESTING:
        cache_key = f"pending_summary:{user.pk}:{as_of.isoformat()}:{days}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
    horizon = as_of + timedelta(days=days)
    entries = _pending_entries(user, as_of, horizon)
    overdue = [e for e in entries if e["alert"] == "overdue"]
    result = {
        "count": len(entries),
        "overdue_count": len(overdue),
        "overdue_total": sum((e["amount"] for e in overdue if e["direction"] == "out"), ZERO),
        "payable_total": sum((e["amount"] for e in entries if e["direction"] == "out"), ZERO),
        "receivable_total": sum((e["amount"] for e in entries if e["direction"] == "in"), ZERO),
    }
    if cache_key:
        cache.set(cache_key, result, 60)
    return result


def account_reconciliation(user, as_of=None):
    """Saldo inicial + entradas − saídas = saldo final, espelhando `_balances_as_of`."""
    as_of = as_of or timezone.localdate()
    accounts = list(FinancialAccount.objects.filter(user=user, is_active=True).order_by("name"))
    accounts_by_id = {account.pk: account for account in accounts}
    entries_total = {account.pk: ZERO for account in accounts}
    exits_total = {account.pk: ZERO for account in accounts}

    movements = FinancialMovement.objects.filter(
        user=user,
        status__in=POSTED_STATUSES,
        settlement_date__isnull=False,
        settlement_date__lte=as_of,
    ).select_related("account", "destination_account")
    for movement in movements.iterator():
        account = accounts_by_id.get(movement.account_id)
        if account and movement.settlement_date > account.opening_date:
            if movement.movement_type in (FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.REFUND):
                entries_total[account.pk] += movement.amount
            elif movement.movement_type in (FinancialMovement.MovementType.EXPENSE, FinancialMovement.MovementType.TRANSFER):
                exits_total[account.pk] += movement.amount
            elif movement.movement_type == FinancialMovement.MovementType.ADJUSTMENT:
                if movement.adjustment_direction == FinancialMovement.AdjustmentDirection.INCREASE:
                    entries_total[account.pk] += movement.amount
                elif movement.adjustment_direction == FinancialMovement.AdjustmentDirection.DECREASE:
                    exits_total[account.pk] += movement.amount
        destination = accounts_by_id.get(movement.destination_account_id)
        if (
            movement.movement_type == FinancialMovement.MovementType.TRANSFER
            and destination
            and movement.settlement_date > destination.opening_date
        ):
            entries_total[destination.pk] += movement.amount

    payments = CardInvoicePayment.objects.filter(
        user=user, is_cancelled=False, paid_date__lte=as_of
    ).select_related("account")
    for payment in payments.iterator():
        account = accounts_by_id.get(payment.account_id)
        if account and payment.paid_date > account.opening_date:
            exits_total[account.pk] += payment.amount

    loads = PrepaidCardEntry.objects.filter(
        user=user,
        entry_type=PrepaidCardEntry.EntryType.LOAD,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__lte=as_of,
        account_id__in=list(accounts_by_id),
    ).select_related("account")
    for load in loads.iterator():
        if load.account_id in accounts_by_id and load.event_date > load.account.opening_date:
            exits_total[load.account_id] += load.amount

    pending = {account.pk: {"count": 0, "total": ZERO} for account in accounts}
    planned = FinancialMovement.objects.filter(
        user=user,
        status__in=(FinancialMovement.Status.PLANNED, FinancialMovement.Status.PENDING),
    ).select_related("account", "destination_account")
    for movement in planned:
        for account_id in {movement.account_id, movement.destination_account_id}:
            if account_id in pending:
                pending[account_id]["count"] += 1
                pending[account_id]["total"] += movement.amount

    rows = []
    for account in accounts:
        opening = account.opening_balance if account.opening_date <= as_of else ZERO
        balance = opening + entries_total[account.pk] - exits_total[account.pk]
        rows.append({
            "account": account,
            "opening": opening,
            "entries": entries_total[account.pk],
            "exits": exits_total[account.pk],
            "balance": balance,
            "pending_count": pending[account.pk]["count"],
            "pending_total": pending[account.pk]["total"],
        })
    return {"as_of": as_of, "rows": rows}


MONTH_LABELS_SHORT = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")


def _month_start(year, month):
    return date(year, month, 1)


def _next_month_start(year, month):
    return date(year + (month == 12), 1 if month == 12 else month + 1, 1)


def _months_ending(year, month, count):
    count = max(1, min(int(count or 12), 24))
    periods = []
    cursor = date(year, month, 1)
    while len(periods) < count:
        periods.append((cursor.year, cursor.month))
        cursor = _next_month_start(cursor.year, cursor.month) - timedelta(days=32)
        cursor = date(cursor.year, cursor.month, 1)
    return list(reversed(periods))


def _delta_percent(current, previous):
    # Base zero ou negativa não produz percentual interpretável (ex.: resultado
    # anterior negativo): a tela mostra "—" em vez de um número distorcido.
    if not previous or previous <= ZERO:
        return None
    return round(float((current - previous) * 100 / previous), 1)


def monthly_series(user, year, month, months=12, account=None, card=None, category=None):
    """Receitas, despesas líquidas e resultado por mês (mesma definição dos relatórios).

    Filtros: conta restringe movimentações (e compras cuja fatura é paga por
    ela); cartão restringe às compras daquele cartão (movimentações ficam de
    fora); categoria restringe todas as fontes à categoria escolhida.
    """
    periods = _months_ending(year, month, months)
    start = _month_start(*periods[0])
    end = _next_month_start(year, month)
    buckets = {
        period: {"income": ZERO, "expenses": ZERO, "refunds": ZERO}
        for period in periods
    }

    if card is None:
        movements = FinancialMovement.objects.filter(
            user=user,
            status__in=POSTED_STATUSES,
            competence_date__gte=start,
            competence_date__lt=end,
            movement_type__in=(
                FinancialMovement.MovementType.INCOME,
                FinancialMovement.MovementType.EXPENSE,
                FinancialMovement.MovementType.REFUND,
            ),
        )
        if account is not None:
            movements = movements.filter(account=account)
        if category is not None:
            movements = movements.filter(category=category)
        for item in movements.values("competence_date", "movement_type").annotate(total=Sum("amount")):
            bucket = buckets[(item["competence_date"].year, item["competence_date"].month)]
            amount = item["total"] or ZERO
            if item["movement_type"] == FinancialMovement.MovementType.INCOME:
                bucket["income"] += amount
            elif item["movement_type"] == FinancialMovement.MovementType.REFUND:
                bucket["refunds"] += amount
            else:
                bucket["expenses"] += amount

    card_purchases = CardTransaction.objects.filter(
        user=user,
        status=CardTransaction.Status.CONFIRMED,
        purchase_date__gte=start,
        purchase_date__lt=end,
    )
    if card is not None:
        card_purchases = card_purchases.filter(card=card)
    if account is not None:
        card_purchases = card_purchases.filter(card__paying_account=account)
    if category is not None:
        card_purchases = card_purchases.filter(category=category)
    for item in card_purchases.values("purchase_date").annotate(total=Sum("amount")):
        buckets[(item["purchase_date"].year, item["purchase_date"].month)]["expenses"] += item["total"] or ZERO

    prepaid_purchases = PrepaidCardEntry.objects.filter(
        user=user,
        entry_type=PrepaidCardEntry.EntryType.PURCHASE,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__gte=start,
        event_date__lt=end,
    )
    if card is not None:
        prepaid_purchases = prepaid_purchases.filter(card=card)
    if account is not None:
        prepaid_purchases = prepaid_purchases.filter(account=account)
    if category is not None:
        prepaid_purchases = prepaid_purchases.filter(category=category)
    for item in prepaid_purchases.values("event_date").annotate(total=Sum("amount")):
        buckets[(item["event_date"].year, item["event_date"].month)]["expenses"] += item["total"] or ZERO

    rows = []
    cumulative = ZERO
    for period_year, period_month in periods:
        bucket = buckets[(period_year, period_month)]
        expenses = bucket["expenses"] - bucket["refunds"]
        result = bucket["income"] - expenses
        cumulative += result
        rows.append({
            "year": period_year,
            "month": period_month,
            "label": f"{period_month:02d}/{period_year}",
            "axis_label": MONTH_LABELS_SHORT[period_month - 1],
            "income": bucket["income"],
            "expenses": expenses,
            "refunds": bucket["refunds"],
            "result": result,
            "cumulative_result": cumulative,
        })
    return rows


def category_distribution(user, year, month, account=None, card=None, category=None):
    """Distribuição por categoria do mês, espelhando `financial_report_snapshot`."""
    start = _month_start(year, month)
    end = _next_month_start(year, month)
    expenses = {}
    incomes = {}

    def _category_row(store, category_id, category_name):
        return store.setdefault(category_id, {"category_id": category_id, "category_name": category_name or "Sem categoria", "amount": ZERO})

    movements = FinancialMovement.objects.filter(
        user=user,
        status__in=POSTED_STATUSES,
        competence_date__gte=start,
        competence_date__lt=end,
        movement_type__in=(
            FinancialMovement.MovementType.INCOME,
            FinancialMovement.MovementType.EXPENSE,
            FinancialMovement.MovementType.REFUND,
        ),
    )
    if card is None:
        if account is not None:
            movements = movements.filter(account=account)
        if category is not None:
            movements = movements.filter(category=category)
        for item in movements.values("category_id", "category__name", "movement_type").annotate(total=Sum("amount")):
            amount = item["total"] or ZERO
            if item["movement_type"] == FinancialMovement.MovementType.INCOME:
                _category_row(incomes, item["category_id"], item["category__name"])["amount"] += amount
            else:
                row = _category_row(expenses, item["category_id"], item["category__name"])
                row["amount"] += -amount if item["movement_type"] == FinancialMovement.MovementType.REFUND else amount

    card_purchases = CardTransaction.objects.filter(
        user=user,
        status=CardTransaction.Status.CONFIRMED,
        purchase_date__gte=start,
        purchase_date__lt=end,
    )
    if card is not None:
        card_purchases = card_purchases.filter(card=card)
    if account is not None:
        card_purchases = card_purchases.filter(card__paying_account=account)
    if category is not None:
        card_purchases = card_purchases.filter(category=category)
    for item in card_purchases.values("category_id", "category__name").annotate(total=Sum("amount")):
        _category_row(expenses, item["category_id"], item["category__name"])["amount"] += item["total"] or ZERO

    prepaid_purchases = PrepaidCardEntry.objects.filter(
        user=user,
        entry_type=PrepaidCardEntry.EntryType.PURCHASE,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__gte=start,
        event_date__lt=end,
    )
    if card is not None:
        prepaid_purchases = prepaid_purchases.filter(card=card)
    if account is not None:
        prepaid_purchases = prepaid_purchases.filter(account=account)
    if category is not None:
        prepaid_purchases = prepaid_purchases.filter(category=category)
    for item in prepaid_purchases.values("category_id", "category__name").annotate(total=Sum("amount")):
        _category_row(expenses, item["category_id"], item["category__name"])["amount"] += item["total"] or ZERO

    def _finalize(store):
        rows = [row for row in store.values() if row["amount"] != ZERO]
        total = sum((row["amount"] for row in rows), ZERO)
        for row in rows:
            row["percent"] = round(float(row["amount"] * 100 / total), 1) if total else 0.0
            row["width"] = max(0.0, min(float(row["percent"]), 100.0))
        rows.sort(key=lambda row: (-row["amount"], row["category_name"].casefold()))
        return rows, total

    expense_rows, total_expenses = _finalize(expenses)
    income_rows, total_income = _finalize(incomes)
    return {
        "expenses": expense_rows,
        "incomes": income_rows,
        "total_expenses": total_expenses,
        "total_income": total_income,
    }


def balance_evolution(user, year, month, months=12, account=None):
    """Saldo consolidado (ou da conta filtrada) ao fim de cada mês da janela."""
    if account is not None:
        accounts = [account]
    else:
        accounts = list(FinancialAccount.objects.filter(user=user, is_active=True).order_by("name"))
    periods = _months_ending(year, month, months)
    last_end = _next_month_start(periods[-1][0], periods[-1][1]) - timedelta(days=1) if periods else None
    # Carrega o histórico uma vez e reaproveita nos 12 meses (antes: 12 varreduras).
    preloaded_movements = []
    preloaded_payments = []
    preloaded_loads = []
    if last_end is not None:
        preloaded_movements = list(FinancialMovement.objects.filter(
            user=user, status__in=POSTED_STATUSES,
            settlement_date__isnull=False, settlement_date__lte=last_end,
        ).select_related("account", "destination_account"))
        preloaded_payments = list(CardInvoicePayment.objects.filter(
            user=user, is_cancelled=False, paid_date__lte=last_end,
        ).select_related("account"))
        preloaded_loads = list(PrepaidCardEntry.objects.filter(
            user=user, entry_type=PrepaidCardEntry.EntryType.LOAD,
            status=PrepaidCardEntry.Status.CONFIRMED, event_date__lte=last_end,
            account_id__in=[account.pk for account in accounts],
        ).select_related("account"))
    rows = []
    for period_year, period_month in periods:
        month_end = _next_month_start(period_year, period_month) - timedelta(days=1)
        balances = _balances_as_of(
            user, accounts, month_end,
            _movements=preloaded_movements, _payments=preloaded_payments, _prepaid_loads=preloaded_loads,
        )
        rows.append({
            "year": period_year,
            "month": period_month,
            "label": f"{period_month:02d}/{period_year}",
            "axis_label": MONTH_LABELS_SHORT[period_month - 1],
            "balance": sum(balances.values(), ZERO),
        })
    return rows


def budget_vs_actual(user, year, month):
    snapshot = monthly_budget_snapshot(user, year, month, timezone.localdate())
    rows = []
    for row in snapshot["rows"]:
        budget = row["budget"]
        planned = budget.amount
        actual = row["actual"]
        percent = round(float(actual * 100 / planned), 1) if planned else 0.0
        rows.append({
            "category_name": budget.category.name,
            "kind": budget.category.kind,
            "planned": planned,
            "actual": actual,
            "difference": row["difference"],
            "percent": percent,
            "width": max(0.0, min(percent, 100.0)),
        })
    return {
        "rows": rows,
        "planned_income": snapshot["planned_income"],
        "actual_income": snapshot["actual_income"],
        "planned_expenses": snapshot["planned_expenses"],
        "actual_expenses": snapshot["actual_expenses"],
        "period_label": snapshot["period_label"],
    }


def projection_vs_actual(user, year, month):
    snapshot = dashboard_snapshot(user, year, month, timezone.localdate())
    return {
        "income": snapshot["income"],
        "expenses": snapshot["expenses"],
        "result": snapshot["result"],
        "actual_balance": snapshot["consolidated_balance"],
        "projected_balance": snapshot["projected_consolidated_balance"],
        "through_date": snapshot["projection_through_date"],
        "is_projection": snapshot["is_projection"],
        "events_count": len(snapshot["projection_events"]),
        "period_label": snapshot["period_label"],
    }


def charts_snapshot(user, year, month, account=None, card=None, category=None):
    extended = monthly_series(user, year, month, months=13, account=account, card=card, category=category)
    series = extended[1:]
    current = extended[-1]
    previous_month = extended[-2]
    previous_year = extended[0]

    comparison = {
        "current": current,
        "previous_month": previous_month,
        "previous_year": previous_year,
        "income_delta_month": _delta_percent(current["income"], previous_month["income"]),
        "income_delta_year": _delta_percent(current["income"], previous_year["income"]),
        "expenses_delta_month": _delta_percent(current["expenses"], previous_month["expenses"]),
        "expenses_delta_year": _delta_percent(current["expenses"], previous_year["expenses"]),
        "result_delta_month": _delta_percent(current["result"], previous_month["result"]),
        "result_delta_year": _delta_percent(current["result"], previous_year["result"]),
    }

    max_value = max([row["income"] for row in series] + [row["expenses"] for row in series] + [ZERO])
    max_result = max([abs(row["result"]) for row in series] + [ZERO])
    step = 560 / max(len(series) - 1, 1)
    result_points = []
    for index, row in enumerate(series):
        center = 20 + index * step
        row["income_height"] = max(0.0, float(row["income"] * 110 / max_value)) if max_value else 0.0
        row["expense_height"] = max(0.0, float(row["expenses"] * 110 / max_value)) if max_value else 0.0
        row["income_y"] = round(118 - row["income_height"], 1)
        row["expense_y"] = round(118 - row["expense_height"], 1)
        row["bar_x_income"] = round(center - 20, 1)
        row["bar_x_expense"] = round(center + 2, 1)
        row["center_x"] = round(center, 1)
        result_y = 63 - (float(row["result"]) * 50 / float(max_result) if max_result else 0.0)
        result_points.append(f"{center:.1f},{result_y:.1f}")
    trend_chart = {
        "max_value": max_value,
        "result_points": " ".join(result_points),
        "baseline_y": 118,
        "zero_y": 63,
    }

    balance_rows = balance_evolution(user, year, month, months=12, account=account)
    balances = [row["balance"] for row in balance_rows]
    low = min(balances + [ZERO])
    high = max(balances + [ZERO])
    span = high - low
    pad = span * Decimal("0.1") if span else (abs(high) * Decimal("0.1") or Decimal("1"))
    low -= pad
    high += pad
    balance_points = []
    for index, row in enumerate(balance_rows):
        center = 20 + index * step
        y = 110 - float((row["balance"] - low) * 100 / (high - low))
        row["x"] = round(center, 1)
        row["y"] = round(y, 1)
        balance_points.append(f"{center:.1f},{y:.1f}")
    balance_chart = {"points": " ".join(balance_points), "min_value": low, "max_value": high}

    month_labels = [
        "janeiro", "fevereiro", "março", "abril", "maio", "junho",
        "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
    ]
    return {
        "series": series,
        "comparison": comparison,
        "distribution": category_distribution(user, year, month, account=account, card=card, category=category),
        "balance_rows": balance_rows,
        "balance_chart": balance_chart,
        "budget": budget_vs_actual(user, year, month),
        "projection": projection_vs_actual(user, year, month),
        "trend_chart": trend_chart,
        "period_year": year,
        "period_month": month,
        "period_label": f"{month_labels[month - 1]} de {year}",
        "months": [(number, label.title()) for number, label in enumerate(month_labels, start=1)],
        "years": range(2025, max(timezone.localdate().year + 2, year + 1)),
    }
