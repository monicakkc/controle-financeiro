from calendar import monthrange
from datetime import date
from decimal import Decimal
from django.db.models import Sum

from .models import CardInvoice, CardInvoicePayment, CardTransaction, PaymentCard, PrepaidCardEntry


ZERO = Decimal("0.00")


def _shift_month(year, month, offset):
    index = year * 12 + month - 1 + offset
    return index // 12, index % 12 + 1


def _date_for_day(year, month, day):
    return date(year, month, min(day, monthrange(year, month)[1]))


def installment_schedule(purchase_date, total_amount, installment_count):
    """Split a purchase evenly and keep every cent, shifting the purchase day by month."""
    cents = int(total_amount * 100)
    base_cents, extra_cents = divmod(cents, installment_count)
    schedule = []
    for index in range(installment_count):
        year, month = _shift_month(purchase_date.year, purchase_date.month, index)
        scheduled_date = _date_for_day(year, month, purchase_date.day)
        amount_cents = base_cents + (1 if index < extra_cents else 0)
        schedule.append({
            "purchase_date": scheduled_date,
            "amount": Decimal(amount_cents) / Decimal("100"),
            "number": index + 1,
            "count": installment_count,
        })
    return schedule


def prepaid_card_balance(card, as_of=None, exclude_pk=None):
    from django.utils import timezone

    as_of = as_of or timezone.localdate()
    entries = PrepaidCardEntry.objects.filter(
        card=card,
        user_id=card.user_id,
        status=PrepaidCardEntry.Status.CONFIRMED,
        event_date__lte=as_of,
    )
    if exclude_pk is not None:
        entries = entries.exclude(pk=exclude_pk)
    opening = entries.filter(entry_type=PrepaidCardEntry.EntryType.OPENING).order_by("event_date").first()
    if opening:
        balance = opening.amount
        subsequent = entries.filter(event_date__gte=opening.event_date).exclude(pk=opening.pk)
    else:
        balance = ZERO
        subsequent = entries
    additions = subsequent.filter(entry_type=PrepaidCardEntry.EntryType.LOAD).aggregate(total=Sum("amount"))["total"] or ZERO
    purchases = subsequent.filter(entry_type=PrepaidCardEntry.EntryType.PURCHASE).aggregate(total=Sum("amount"))["total"] or ZERO
    return balance + additions - purchases


def invoice_dates(purchase_date, closing_day, due_day):
    """Return the statement period start, close date and due date for one purchase."""
    close_this_month = _date_for_day(purchase_date.year, purchase_date.month, closing_day)
    if purchase_date <= close_this_month:
        close_date = close_this_month
    else:
        next_year, next_month = _shift_month(purchase_date.year, purchase_date.month, 1)
        close_date = _date_for_day(next_year, next_month, closing_day)

    previous_year, previous_month = _shift_month(close_date.year, close_date.month, -1)
    previous_close = _date_for_day(previous_year, previous_month, closing_day)
    period_start = date.fromordinal(previous_close.toordinal() + 1)

    due_same_month = _date_for_day(close_date.year, close_date.month, due_day)
    if due_same_month > close_date:
        due_date = due_same_month
    else:
        due_year, due_month = _shift_month(close_date.year, close_date.month, 1)
        due_date = _date_for_day(due_year, due_month, due_day)
    return period_start, close_date, due_date


def _transaction_row(item, status_label=None):
    return {
        "id": item.pk,
        "purchase_date": item.purchase_date,
        "description": item.description,
        "amount": item.amount,
        "status_label": status_label or item.get_status_display().lower(),
        "installment_label": f"Parcela {item.installment_number}/{item.installment_count}" if item.purchase_plan_id else None,
    }


def _invoice_line_row(line):
    status = dict(CardTransaction.Status.choices).get(line.status_snapshot, line.status_snapshot)
    return {
        "id": line.transaction_id,
        "purchase_date": line.purchase_date_snapshot,
        "description": line.description_snapshot,
        "amount": line.amount,
        "status_label": status.lower(),
        "installment_label": None,
    }


def card_statement_snapshot(user, due_year, due_month, as_of=None):
    from django.utils import timezone

    as_of = as_of or timezone.localdate()
    statements = {}
    invoices = CardInvoice.objects.filter(
        user=user, is_cancelled=False, due_date__year=due_year, due_date__month=due_month
    ).select_related("card", "card__paying_account").prefetch_related("lines", "payment")
    closed_keys = set()
    for invoice in invoices:
        key = (invoice.card_id, invoice.closing_date)
        closed_keys.add(key)
        try:
            payment = invoice.payment
        except CardInvoicePayment.DoesNotExist:
            payment = None
        paid = bool(payment and not payment.is_cancelled)
        statements[key] = {
            "card": invoice.card,
            "invoice": invoice,
            "period_start": invoice.period_start,
            "close_date": invoice.closing_date,
            "due_date": invoice.due_date,
            "realized": invoice.amount,
            "forecast": ZERO,
            "projected_total": invoice.amount,
            "paid_amount": invoice.amount if paid else ZERO,
            "balance_due": ZERO if paid else invoice.amount,
            "is_closed": True,
            "is_paid": paid,
            "status_label": "Paga" if paid else "Fechada · aguardando pagamento",
            "can_close": False,
            "can_pay": not paid,
            "can_cancel_invoice": not paid,
            "is_voided": False,
            "payment": payment,
            "transactions": [_invoice_line_row(line) for line in invoice.lines.all()],
        }

    voided_invoices = CardInvoice.objects.filter(
        user=user, is_cancelled=True, due_date__year=due_year, due_date__month=due_month
    ).select_related("card").prefetch_related("lines")
    for invoice in voided_invoices:
        key = (invoice.card_id, invoice.closing_date, invoice.pk)
        statements[key] = {
            "card": invoice.card,
            "invoice": invoice,
            "period_start": invoice.period_start,
            "close_date": invoice.closing_date,
            "due_date": invoice.due_date,
            "realized": invoice.amount,
            "forecast": ZERO,
            "projected_total": invoice.amount,
            "paid_amount": ZERO,
            "balance_due": ZERO,
            "is_closed": True,
            "is_paid": False,
            "is_voided": True,
            "status_label": f"Anulada · revisão {invoice.revision}",
            "can_close": False,
            "can_pay": False,
            "can_cancel_invoice": False,
            "payment": None,
            "transactions": [_invoice_line_row(line) for line in invoice.lines.all()],
        }

    transactions = CardTransaction.objects.filter(user=user).exclude(
        status=CardTransaction.Status.CANCELLED
    ).select_related("card", "card__paying_account", "category")

    for item in transactions.iterator():
        card = item.card
        if card.card_type != PaymentCard.CardType.CREDIT:
            continue
        period_start, close_date, due_date = invoice_dates(item.purchase_date, card.closing_day, card.due_day)
        if (due_date.year, due_date.month) != (due_year, due_month):
            continue
        key = (card.pk, close_date)
        if key in closed_keys:
            continue
        statement = statements.setdefault(key, {
            "card": card,
            "period_start": period_start,
            "close_date": close_date,
            "due_date": due_date,
            "realized": ZERO,
            "forecast": ZERO,
            "transactions": [],
            "is_closed": False,
            "is_paid": False,
            "can_pay": False,
            "can_cancel_invoice": False,
            "is_voided": False,
            "payment": None,
        })
        if item.status == CardTransaction.Status.CONFIRMED:
            statement["realized"] += item.amount
        else:
            statement["forecast"] += item.amount
        statement["transactions"].append(_transaction_row(item))

    rows = list(statements.values())
    for row in rows:
        if not row["is_closed"]:
            row["projected_total"] = row["realized"] + row["forecast"]
            row["paid_amount"] = ZERO
            row["balance_due"] = ZERO
            row["can_close"] = row["close_date"] < as_of and row["forecast"] == ZERO and row["realized"] > ZERO
            if row["close_date"] >= as_of:
                row["status_label"] = "Em formação"
            elif row["forecast"] > ZERO:
                row["status_label"] = "Previsões pendentes"
            elif row["can_close"]:
                row["status_label"] = "Pronta para fechar"
            else:
                row["status_label"] = "Sem compras realizadas"
        row["transactions"].sort(key=lambda item: (item["purchase_date"], item["description"].casefold()))
    return sorted(rows, key=lambda row: (row["due_date"], row["card"].name.casefold()))
