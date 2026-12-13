from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from .models import CardPurchase, CardTransaction


CENT = Decimal("0.01")


def _present_value(payment, periods, monthly_rate):
    if periods <= 0 or payment <= 0 or monthly_rate <= Decimal("-1"):
        return None
    if monthly_rate == 0:
        return payment * periods
    growth = (Decimal("1") + monthly_rate) ** periods
    return payment * (growth - 1) / (monthly_rate * growth)


def _implied_monthly_rate(payment, periods, quote):
    """Solve the ordinary-annuity RATE relation for a non-negative monthly rate."""
    if not payment or not periods or not quote or min(payment, quote) <= 0:
        return None
    with localcontext() as context:
        context.prec = 40
        no_interest_total = payment * periods
        if quote > no_interest_total:
            return None
        if quote == no_interest_total:
            return Decimal("0")

        low = Decimal("0")
        high = Decimal("0.01")
        max_rate = Decimal("100")
        while _present_value(payment, periods, high) > quote and high < max_rate:
            high = min(high * 2, max_rate)
        if _present_value(payment, periods, high) > quote:
            return None

        for _ in range(120):
            middle = (low + high) / 2
            if _present_value(payment, periods, middle) > quote:
                low = middle
            else:
                high = middle
        return (low + high) / 2


def debt_estimate(debt):
    """Return explainable, indicative settlement values for the debt list."""
    result = {
        "implied_rate_percent": None,
        "estimate_rate_percent": None,
        "estimate_source": None,
        "settlement_estimate": None,
        "last_installment_advance_estimate": None,
        "estimate_message": "Informe parcela, taxa e parcelas restantes para estimar o valor presente.",
    }
    payment = debt.monthly_payment
    periods = debt.remaining_installments
    if payment is None or periods is None or payment <= 0 or periods <= 0:
        return result

    rate = None
    if debt.payoff_quote is not None and debt.quote_remaining_installments:
        rate = _implied_monthly_rate(payment, debt.quote_remaining_installments, debt.payoff_quote)
        if rate is None:
            result["estimate_message"] = "Não foi possível estimar uma taxa mensal positiva com os dados da cotação; confira os valores informados pelo credor."
            return result
        result["implied_rate_percent"] = (rate * 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        result["estimate_source"] = "taxa implícita na cotação do credor"
    elif debt.monthly_interest_rate is not None:
        rate = debt.monthly_interest_rate / Decimal("100")
        result["estimate_source"] = "taxa mensal informada"

    if rate is None:
        result["estimate_message"] = "Preencha a taxa mensal ou a cotação de quitação do credor para estimar o valor presente das parcelas."
        return result

    try:
        present_value = _present_value(payment, periods, rate)
        if present_value is None:
            return result
        result["estimate_rate_percent"] = (rate * 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        result["settlement_estimate"] = present_value.quantize(CENT, rounding=ROUND_HALF_UP)
        result["last_installment_advance_estimate"] = (
            payment / ((Decimal("1") + rate) ** periods)
        ).quantize(CENT, rounding=ROUND_HALF_UP)
        result["estimate_message"] = "Estimativa pelo valor presente das parcelas restantes; confirme o valor de quitação diretamente com o credor."
    except (InvalidOperation, OverflowError, ZeroDivisionError):
        result["estimate_message"] = "Não foi possível calcular a estimativa com os valores informados."
    return result


def card_installment_debts(user):
    """Expose realized card installment plans as liabilities, without new expenses."""
    purchases = CardPurchase.objects.filter(
        user=user,
        status=CardPurchase.Status.CONFIRMED,
        installment_count__gt=1,
    ).select_related("card").prefetch_related(
        "installments__invoice_lines__invoice__payment",
    ).order_by("-purchase_date", "description")

    rows = []
    for purchase in purchases:
        installments = [
            item for item in purchase.installments.all()
            if item.status == CardTransaction.Status.CONFIRMED
        ]
        open_amount = Decimal("0.00")
        paid_count = 0
        for item in installments:
            is_paid = False
            for line in item.invoice_lines.all():
                invoice = line.invoice
                payment = getattr(invoice, "payment", None)
                if not invoice.is_cancelled and payment and not payment.is_cancelled:
                    is_paid = True
                    break
            if is_paid:
                paid_count += 1
            else:
                open_amount += item.amount

        rows.append({
            "purchase": purchase,
            "card": purchase.card,
            "total_amount": purchase.total_amount,
            "open_amount": open_amount,
            "installment_count": purchase.installment_count,
            "remaining_installments": max(len(installments) - paid_count, 0),
            "paid_installments": paid_count,
            "edit_transaction_id": installments[0].pk if installments else None,
        })
    return rows
