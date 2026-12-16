"""Popula a conta fictícia `demo` para a demonstração pública (Vercel).

Uso:
    python manage.py seed_demo           # cria se ainda não existir
    python manage.py seed_demo --reset   # apaga os dados do demo e recria

Idempotente: sem --reset, rodar de novo não duplica nada. Os dados são
100% fictícios e pertencem somente ao usuário `demo`.
"""
from calendar import monthrange
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from dashboard.card_services import installment_schedule
from dashboard.models import (
    CardInvoice,
    CardPurchase,
    CardTransaction,
    CardTransactionAudit,
    Category,
    Debt,
    FinancialAccount,
    FinancialGoal,
    FinancialMovement,
    GoalContribution,
    MonthlyBudget,
    MonthlyBudgetRecurrence,
    PaymentCard,
    PrepaidCardEntry,
    RecurringMovement,
)

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "Demo#2026Ficticia"


def _safe_day(year, month, day):
    return min(day, monthrange(year, month)[1])


class Command(BaseCommand):
    help = "Cria (ou, com --reset, recria) o usuário de demonstração com dados fictícios."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Apaga os dados do demo e recria do zero.")

    def handle(self, *args, **options):
        User = get_user_model()
        existing = User.objects.filter(username=DEMO_USERNAME).first()
        if existing and not options["reset"]:
            self.stdout.write("Usuário demo já existe — nada a fazer (use --reset para recriar).")
            return
        with transaction.atomic():
            if existing:
                self._wipe_demo_data(existing)
                user = existing
                user.set_password(DEMO_PASSWORD)
                user.email = "demo@example.com"
                user.first_name = "Usuário"
                user.last_name = "Demo"
                user.save()
            else:
                user = User.objects.create_user(
                    username=DEMO_USERNAME, password=DEMO_PASSWORD,
                    email="demo@example.com", first_name="Usuário", last_name="Demo",
                )
            self._populate(user)
        self.stdout.write(self.style.SUCCESS(f"Demo pronta: usuário '{DEMO_USERNAME}' (dados fictícios)."))

    def _wipe_demo_data(self, user):
        GoalContribution.objects.filter(user=user).delete()
        FinancialMovement.objects.filter(user=user).delete()
        CardInvoice.objects.filter(user=user).delete()
        CardTransaction.objects.filter(user=user).delete()
        CardPurchase.objects.filter(user=user).delete()
        PrepaidCardEntry.objects.filter(user=user).delete()
        Debt.objects.filter(user=user).delete()
        FinancialGoal.objects.filter(user=user).delete()
        MonthlyBudget.objects.filter(user=user).delete()
        MonthlyBudgetRecurrence.objects.filter(user=user).delete()
        RecurringMovement.objects.filter(user=user).delete()
        PaymentCard.objects.filter(user=user).delete()
        FinancialAccount.objects.filter(user=user).delete()
        Category.objects.filter(user=user).delete()

    def _populate(self, user):
        today = timezone.localdate()
        first = today.replace(day=1)

        def on(offset_days):
            from datetime import date as _date

            candidate = _date(first.year, first.month, _safe_day(first.year, first.month, 1 + offset_days))
            return min(candidate, today)

        # Data-base no último dia do mês anterior: o salário do dia 1º já conta no saldo.
        opening_date = first - timedelta(days=1)
        account = FinancialAccount.objects.create(
            user=user, name="Conta Principal", account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("1500.00"), opening_date=opening_date,
        )
        reserve = FinancialAccount.objects.create(
            user=user, name="Reserva", account_type=FinancialAccount.AccountType.INVESTMENT,
            opening_balance=Decimal("0.00"), opening_date=opening_date,
        )
        salary = Category.objects.create(user=user, name="Salário", kind=Category.Kind.INCOME)
        moradia = Category.objects.create(user=user, name="Moradia", kind=Category.Kind.EXPENSE)
        mercado = Category.objects.create(user=user, name="Mercado", kind=Category.Kind.EXPENSE)
        transporte = Category.objects.create(user=user, name="Transporte", kind=Category.Kind.EXPENSE)

        def movement(description, amount, kind, status, when, category=None, dest=None, due=None, settlement=True):
            return FinancialMovement.objects.create(
                user=user, description=description, amount=Decimal(amount),
                movement_type=kind, status=status, competence_date=when,
                due_date=due, settlement_date=when if settlement else None,
                account=account, destination_account=dest, category=category,
            )

        movement("Salário mensal", "5200.00", FinancialMovement.MovementType.INCOME,
                 FinancialMovement.Status.CONFIRMED, first, salary)
        movement("Aluguel", "1450.00", FinancialMovement.MovementType.EXPENSE,
                 FinancialMovement.Status.CONFIRMED, on(4), moradia)
        movement("Mercado da semana", "320.00", FinancialMovement.MovementType.EXPENSE,
                 FinancialMovement.Status.CONFIRMED, on(9), mercado)
        transfer = movement("Aporte para a reserva", "300.00", FinancialMovement.MovementType.TRANSFER,
                            FinancialMovement.Status.CONFIRMED, on(11), None, dest=reserve)
        next_month = first.replace(day=28) + timedelta(days=4)
        next_month = next_month.replace(day=1) + timedelta(days=14)
        movement("Passagem programada", "180.00", FinancialMovement.MovementType.EXPENSE,
                 FinancialMovement.Status.PLANNED, next_month, transporte, due=next_month, settlement=False)

        MonthlyBudget.objects.create(
            user=user, category=moradia, year=today.year, month=today.month, amount=Decimal("1800.00"),
        )
        MonthlyBudgetRecurrence.objects.create(
            user=user, category=mercado, amount=Decimal("500.00"),
            start_year=today.year, start_month=today.month,
        )

        credit = PaymentCard.objects.create(
            user=user, name="Cartão Exemplo", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("2000.00"), closing_day=20, due_day=26, paying_account=account,
        )
        purchase = CardPurchase.objects.create(
            user=user, card=credit, category=mercado, description="Compra parcelada exemplo",
            total_amount=Decimal("300.00"), purchase_date=on(4), installment_count=3,
            status=CardPurchase.Status.CONFIRMED,
        )
        for item in installment_schedule(purchase.purchase_date, purchase.total_amount, 3):
            tx = CardTransaction.objects.create(
                user=user, purchase_plan=purchase, card=credit, category=mercado,
                description=purchase.description, amount=item["amount"],
                purchase_date=item["purchase_date"], installment_number=item["number"],
                installment_count=item["count"], status=CardTransaction.Status.CONFIRMED,
            )
            CardTransactionAudit.objects.create(
                user=user, transaction=tx, action=CardTransactionAudit.Action.CREATED,
                after={"amount": format(tx.amount, "f")},
            )

        prepaid = PaymentCard.objects.create(
            user=user, name="Alimentação Exemplo", card_type=PaymentCard.CardType.PREPAID,
        )
        PrepaidCardEntry.objects.create(
            user=user, card=prepaid, entry_type=PrepaidCardEntry.EntryType.OPENING,
            description="Saldo inicial", amount=Decimal("200.00"), event_date=first,
            status=PrepaidCardEntry.Status.CONFIRMED,
        )
        PrepaidCardEntry.objects.create(
            user=user, card=prepaid, entry_type=PrepaidCardEntry.EntryType.LOAD,
            description="Recarga mensal", amount=Decimal("150.00"), event_date=on(2),
            status=PrepaidCardEntry.Status.CONFIRMED, account=account,
        )
        PrepaidCardEntry.objects.create(
            user=user, card=prepaid, entry_type=PrepaidCardEntry.EntryType.PURCHASE,
            description="Almoço", amount=Decimal("64.90"), event_date=today,
            status=PrepaidCardEntry.Status.CONFIRMED, category=mercado,
        )

        goal = FinancialGoal.objects.create(
            user=user, name="Reserva de emergência", reserve_account=reserve,
            target_amount=Decimal("1000.00"), initial_saved=Decimal("100.00"),
            target_date=today + timedelta(days=180),
        )
        contribution = GoalContribution.objects.create(
            user=user, goal=goal, source_account=account, date=on(11),
            direction=GoalContribution.Direction.DEPOSIT, amount=Decimal("300.00"),
            status=GoalContribution.Status.CONFIRMED,
        )
        contribution.movement = transfer
        contribution.save(update_fields=["movement"])

        Debt.objects.create(
            user=user, name="Cartão da loja", creditor="Loja Exemplo",
            original_amount=Decimal("1200.00"), current_balance=Decimal("880.00"),
            monthly_payment=Decimal("100.00"), remaining_installments=9,
            payoff_quote=Decimal("805.00"), quote_remaining_installments=9,
            next_due_date=today + timedelta(days=14),
        )
        RecurringMovement.objects.create(
            user=user, description="Internet mensal", movement_type=FinancialMovement.MovementType.EXPENSE,
            amount=Decimal("99.90"), account=account, category=moradia, day_of_month=10, start_date=first,
        )
