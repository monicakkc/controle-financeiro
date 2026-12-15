from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dashboard.card_services import card_statement_snapshot, installment_schedule, prepaid_card_balance
from dashboard.debt_services import card_installment_debts, debt_estimate
from dashboard.models import (
    CardInvoice,
    CardInvoiceLine,
    CardInvoicePayment,
    CardPurchase,
    CardTransaction,
    Category,
    CsvImportBatch,
    CsvImportCategoryRule,
    Debt,
    DebtPayment,
    FinancialAccount,
    FinancialGoal,
    FinancialMovement,
    GoalContribution,
    MonthlyBudget,
    MonthlyBudgetRecurrence,
    PaymentCard,
    PrepaidCardEntry,
)
from dashboard.services import dashboard_snapshot, monthly_budget_snapshot
from dashboard.views import _category_rule_key, _preview_csv_batch, _read_csv


class FinancialTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="qa-owner", password="qa-test-password")
        self.other_user = User.objects.create_user(username="qa-other", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta principal QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.reserve = FinancialAccount.objects.create(
            user=self.user,
            name="Reserva QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.expense_category = Category.objects.create(
            user=self.user, name="Casa QA", kind=Category.Kind.EXPENSE
        )
        self.other_expense_category = Category.objects.create(
            user=self.user, name="Mercado QA", kind=Category.Kind.EXPENSE
        )
        self.income_category = Category.objects.create(
            user=self.user, name="Salário QA", kind=Category.Kind.INCOME
        )

    def add_movement(self, *, kind, amount, status, event_date, account=None,
                     destination=None, category=None, settlement_date=None,
                     due_date=None, user=None, description="Movimento QA"):
        return FinancialMovement.objects.create(
            user=user or self.user,
            description=description,
            amount=Decimal(amount),
            movement_type=kind,
            status=status,
            competence_date=event_date,
            due_date=due_date,
            settlement_date=settlement_date,
            account=account,
            destination_account=destination,
            category=category,
        )


class BalanceAndBudgetRulesTests(FinancialTestCase):
    def test_transfers_are_neutral_to_result_and_future_expense_only_affects_projection(self):
        self.add_movement(
            kind=FinancialMovement.MovementType.INCOME,
            amount="200.00",
            status=FinancialMovement.Status.CONFIRMED,
            event_date=date(2026, 6, 8),
            settlement_date=date(2026, 6, 8),
            account=self.account,
            category=self.income_category,
        )
        self.add_movement(
            kind=FinancialMovement.MovementType.TRANSFER,
            amount="40.00",
            status=FinancialMovement.Status.CONFIRMED,
            event_date=date(2026, 6, 9),
            settlement_date=date(2026, 6, 9),
            account=self.account,
            destination=self.reserve,
        )
        self.add_movement(
            kind=FinancialMovement.MovementType.EXPENSE,
            amount="30.00",
            status=FinancialMovement.Status.PLANNED,
            event_date=date(2026, 6, 20),
            due_date=date(2026, 6, 20),
            account=self.account,
            category=self.expense_category,
        )
        self.add_movement(
            kind=FinancialMovement.MovementType.EXPENSE,
            amount="90.00",
            status=FinancialMovement.Status.CANCELLED,
            event_date=date(2026, 6, 9),
            account=self.account,
            category=self.expense_category,
        )

        snapshot = dashboard_snapshot(self.user, 2026, 6, as_of=date(2026, 6, 10))
        balances = {row["account"].pk: row["balance"] for row in snapshot["account_rows"]}

        self.assertEqual(snapshot["income"], Decimal("200.00"))
        self.assertEqual(snapshot["expenses"], Decimal("0.00"))
        self.assertEqual(snapshot["result"], Decimal("200.00"))
        self.assertEqual(balances[self.account.pk], Decimal("660.00"))
        self.assertEqual(balances[self.reserve.pk], Decimal("40.00"))
        self.assertEqual(snapshot["projected_consolidated_balance"], Decimal("670.00"))
        self.assertEqual(len(snapshot["projection_events"]), 1)

    def test_budget_uses_confirmed_actuals_refunds_and_explicit_plan_over_recurring(self):
        MonthlyBudget.objects.create(
            user=self.user, category=self.expense_category, year=2026, month=6,
            amount=Decimal("100.00"),
        )
        MonthlyBudgetRecurrence.objects.create(
            user=self.user, category=self.expense_category, amount=Decimal("900.00"),
            start_year=2026, start_month=1,
        )
        MonthlyBudgetRecurrence.objects.create(
            user=self.user, category=self.other_expense_category, amount=Decimal("80.00"),
            start_year=2026, start_month=1,
        )
        for kind, amount, status in (
            (FinancialMovement.MovementType.EXPENSE, "60.00", FinancialMovement.Status.CONFIRMED),
            (FinancialMovement.MovementType.REFUND, "10.00", FinancialMovement.Status.CONFIRMED),
            (FinancialMovement.MovementType.EXPENSE, "50.00", FinancialMovement.Status.PLANNED),
        ):
            self.add_movement(
                kind=kind, amount=amount, status=status, event_date=date(2026, 6, 7),
                account=self.account, category=self.expense_category,
            )

        snapshot = monthly_budget_snapshot(self.user, 2026, 6, as_of=date(2026, 6, 10))
        rows = {row["budget"].category_id: row for row in snapshot["rows"]}

        self.assertEqual(rows[self.expense_category.pk]["actual"], Decimal("50.00"))
        self.assertEqual(rows[self.expense_category.pk]["difference"], Decimal("50.00"))
        self.assertEqual(rows[self.other_expense_category.pk]["source"], "recurring")
        self.assertEqual(snapshot["planned_expenses"], Decimal("180.00"))
        self.assertEqual(snapshot["actual_expenses"], Decimal("50.00"))


class CardRulesTests(FinancialTestCase):
    def setUp(self):
        super().setUp()
        self.credit_card = PaymentCard.objects.create(
            user=self.user, name="Crédito QA", card_type=PaymentCard.CardType.CREDIT,
            closing_day=20, due_day=26, paying_account=self.account,
        )

    def test_installment_schedule_preserves_cents_and_month_end(self):
        rows = installment_schedule(date(2026, 1, 31), Decimal("100.00"), 3)

        self.assertEqual([row["amount"] for row in rows], [
            Decimal("33.34"), Decimal("33.33"), Decimal("33.33"),
        ])
        self.assertEqual(sum((row["amount"] for row in rows), Decimal("0.00")), Decimal("100.00"))
        self.assertEqual([row["purchase_date"] for row in rows], [
            date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31),
        ])

    def test_paid_invoice_reduces_cash_once_and_installment_debt_excludes_paid_line(self):
        purchase = CardPurchase.objects.create(
            user=self.user, card=self.credit_card, category=self.expense_category,
            description="Compra parcelada QA", total_amount=Decimal("100.00"),
            purchase_date=date(2026, 6, 5), installment_count=3,
            status=CardPurchase.Status.CONFIRMED,
        )
        installments = [CardTransaction.objects.create(
            user=self.user, purchase_plan=purchase, card=self.credit_card,
            category=self.expense_category, description=purchase.description,
            amount=row["amount"], purchase_date=row["purchase_date"],
            installment_number=row["number"], installment_count=row["count"],
            status=CardTransaction.Status.CONFIRMED,
        ) for row in installment_schedule(purchase.purchase_date, purchase.total_amount, purchase.installment_count)]
        first = installments[0]
        invoice = CardInvoice.objects.create(
            user=self.user, card=self.credit_card, period_start=date(2026, 5, 21),
            closing_date=date(2026, 6, 20), due_date=date(2026, 7, 26),
            amount=first.amount,
        )
        CardInvoiceLine.objects.create(
            invoice=invoice, transaction=first, amount=first.amount,
            description_snapshot=first.description, category_snapshot=self.expense_category.name,
            purchase_date_snapshot=first.purchase_date, status_snapshot=first.status,
        )
        CardInvoicePayment.objects.create(
            user=self.user, invoice=invoice, account=self.account,
            amount=invoice.amount, paid_date=date(2026, 6, 25),
        )

        snapshot = dashboard_snapshot(self.user, 2026, 6, as_of=date(2026, 6, 30))
        debts = card_installment_debts(self.user)
        statements = card_statement_snapshot(self.user, 2026, 7, as_of=date(2026, 6, 30))

        self.assertEqual(snapshot["expenses"], first.amount)
        self.assertEqual(snapshot["account_rows"][0]["balance"], Decimal("466.66"))
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 0)
        self.assertEqual(debts[0]["paid_installments"], 1)
        self.assertEqual(debts[0]["remaining_installments"], 2)
        self.assertEqual(debts[0]["open_amount"], Decimal("66.66"))
        self.assertEqual(statements[0]["paid_amount"], first.amount)

    def test_prepaid_balance_excludes_future_and_cancelled_entries(self):
        card = PaymentCard.objects.create(
            user=self.user, name="Alimentação QA", card_type=PaymentCard.CardType.PREPAID,
        )
        entries = [
            (PrepaidCardEntry.EntryType.OPENING, "100.00", date(2026, 6, 1), PrepaidCardEntry.Status.CONFIRMED),
            (PrepaidCardEntry.EntryType.LOAD, "50.00", date(2026, 6, 2), PrepaidCardEntry.Status.CONFIRMED),
            (PrepaidCardEntry.EntryType.PURCHASE, "20.00", date(2026, 6, 3), PrepaidCardEntry.Status.CONFIRMED),
            (PrepaidCardEntry.EntryType.LOAD, "200.00", date(2026, 6, 20), PrepaidCardEntry.Status.PLANNED),
            (PrepaidCardEntry.EntryType.PURCHASE, "5.00", date(2026, 6, 4), PrepaidCardEntry.Status.CANCELLED),
        ]
        for entry_type, amount, event_date, status in entries:
            PrepaidCardEntry.objects.create(
                user=self.user, card=card, entry_type=entry_type,
                description="Entrada QA", amount=Decimal(amount), event_date=event_date,
                status=status,
                category=self.expense_category if entry_type == PrepaidCardEntry.EntryType.PURCHASE else None,
            )

        self.assertEqual(prepaid_card_balance(card, as_of=date(2026, 6, 10)), Decimal("130.00"))


class ImportAndAccessRulesTests(FinancialTestCase):
    def test_import_memory_applies_category_and_repeated_file_row_is_flagged(self):
        CsvImportCategoryRule.objects.create(
            user=self.user, kind=Category.Kind.EXPENSE,
            description_key=_category_rule_key("Supermercado Central"),
            category=self.expense_category,
        )
        batch = CsvImportBatch.objects.create(
            user=self.user, account=self.account, file_name="qa.csv",
            headers=["Data", "Descrição", "Valor"],
            mapping={
                "date_column": "Data", "description_column": "Descrição",
                "amount_column": "Valor", "date_format": "auto",
                "amount_mode": "negative_expense",
            },
            rows=[
                {"Data": "10/06/2026", "Descrição": "Supermercado Central", "Valor": "-25,90"},
                {"Data": "10/06/2026", "Descrição": "Supermercado Central", "Valor": "-25,90"},
            ],
        )

        rows = _preview_csv_batch(batch)

        self.assertEqual(rows[0]["category"], self.expense_category)
        self.assertEqual(rows[0]["category_source"], "memória")
        self.assertFalse(rows[0]["duplicate"])
        self.assertTrue(rows[1]["duplicate"])

    def test_csv_reports_a_row_with_more_fields_than_header(self):
        raw = "Data;Descrição;Valor\n10/06/2026;Mercado;10,00;extra\n".encode("utf-8")

        with self.assertRaisesRegex(ValueError, "linha 2 tem mais campos"):
            _read_csv(raw, ";")

    def test_private_routes_are_scoped_and_state_changes_require_post(self):
        anonymous = self.client.get(reverse("movement_list"))
        self.assertEqual(anonymous.status_code, 302)

        self.client.force_login(self.user)
        other_account = FinancialAccount.objects.create(
            user=self.other_user, name="Conta privada", account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"), opening_date=date(2026, 1, 1),
        )
        response = self.client.get(reverse("account_edit", args=[other_account.pk]))
        self.assertEqual(response.status_code, 404)

        response = self.client.get(reverse("account_toggle", args=[self.account.pk]))
        self.assertEqual(response.status_code, 405)
        self.account.refresh_from_db()
        self.assertTrue(self.account.is_active)


class DebtAndGoalFlowTests(FinancialTestCase):
    def setUp(self):
        super().setUp()
        self.today = timezone.localdate()
        self.debt = Debt.objects.create(
            user=self.user, name="Dívida QA", creditor="Credor QA",
            current_balance=Decimal("200.00"), monthly_payment=Decimal("50.00"),
            remaining_installments=4, next_due_date=self.today,
        )
        self.goal = FinancialGoal.objects.create(
            user=self.user, name="Reserva QA", reserve_account=self.reserve,
            target_amount=Decimal("300.00"), initial_saved=Decimal("0.00"),
        )
        self.client.force_login(self.user)

    def test_debt_payment_creates_one_expense_and_cancel_restores_balance_with_audit(self):
        response = self.client.post(reverse("debt_payment_create", args=[self.debt.pk]), {
            "date": self.today.isoformat(), "amount": "50.00", "account": str(self.account.pk),
            "category": str(self.expense_category.pk), "status": DebtPayment.Status.CONFIRMED,
            "note": "",
        })
        self.assertEqual(response.status_code, 302)
        payment = DebtPayment.objects.get(debt=self.debt)
        movement = payment.movement
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 1)
        snapshot = dashboard_snapshot(self.user, self.today.year, self.today.month, as_of=self.today)
        self.assertEqual(snapshot["expenses"], Decimal("50.00"))
        self.assertEqual(snapshot["account_rows"][0]["balance"], Decimal("450.00"))

        # Lista sem parâmetros redireciona para o mês corrente; seguir o redirect.
        listing = self.client.get(reverse("movement_list"), follow=True)
        self.assertContains(listing, "Editar pagamento")
        self.assertContains(listing, reverse("debt_payment_edit", args=[payment.pk]))
        self.assertContains(listing, reverse("debt_payment_cancel", args=[payment.pk]))
        self.assertNotContains(listing, reverse("movement_edit", args=[movement.pk]))

        response = self.client.post(reverse("debt_payment_cancel", args=[payment.pk]))
        self.assertEqual(response.status_code, 302)
        payment.refresh_from_db()
        movement.refresh_from_db()
        self.assertEqual(payment.status, DebtPayment.Status.CANCELLED)
        self.assertEqual(movement.status, FinancialMovement.Status.CANCELLED)
        self.assertEqual(payment.audit_entries.count(), 2)
        self.assertEqual(movement.audit_entries.count(), 2)
        snapshot = dashboard_snapshot(self.user, self.today.year, self.today.month, as_of=self.today)
        self.assertEqual(snapshot["expenses"], Decimal("0.00"))
        self.assertEqual(snapshot["account_rows"][0]["balance"], Decimal("500.00"))

    def test_goal_contribution_remains_a_neutral_transfer_and_uses_goal_actions(self):
        response = self.client.post(reverse("goal_contribution_create", args=[self.goal.pk]), {
            "date": self.today.isoformat(), "direction": GoalContribution.Direction.DEPOSIT,
            "amount": "25.00", "source_account": str(self.account.pk),
            "status": GoalContribution.Status.CONFIRMED, "note": "",
        })
        self.assertEqual(response.status_code, 302)
        contribution = GoalContribution.objects.get(goal=self.goal)
        movement = contribution.movement
        snapshot = dashboard_snapshot(self.user, self.today.year, self.today.month, as_of=self.today)
        balances = {row["account"].pk: row["balance"] for row in snapshot["account_rows"]}
        self.assertEqual(snapshot["income"], Decimal("0.00"))
        self.assertEqual(snapshot["expenses"], Decimal("0.00"))
        self.assertEqual(balances[self.account.pk], Decimal("475.00"))
        self.assertEqual(balances[self.reserve.pk], Decimal("25.00"))

        listing = self.client.get(reverse("movement_list"), follow=True)
        self.assertContains(listing, "Editar aporte")
        self.assertContains(listing, reverse("goal_contribution_edit", args=[contribution.pk]))
        self.assertContains(listing, reverse("goal_contribution_cancel", args=[contribution.pk]))
        self.assertNotContains(listing, reverse("movement_edit", args=[movement.pk]))

        response = self.client.post(reverse("goal_contribution_cancel", args=[contribution.pk]))
        self.assertEqual(response.status_code, 302)
        contribution.refresh_from_db()
        movement.refresh_from_db()
        self.assertEqual(contribution.status, GoalContribution.Status.CANCELLED)
        self.assertEqual(movement.status, FinancialMovement.Status.CANCELLED)
        snapshot = dashboard_snapshot(self.user, self.today.year, self.today.month, as_of=self.today)
        balances = {row["account"].pk: row["balance"] for row in snapshot["account_rows"]}
        self.assertEqual(balances[self.account.pk], Decimal("500.00"))
        self.assertEqual(balances[self.reserve.pk], Decimal("0.00"))


class DebtEstimateTests(TestCase):
    def test_zero_rate_estimate_equals_sum_of_remaining_installments(self):
        debt = Debt(
            monthly_payment=Decimal("100.00"), remaining_installments=12,
            monthly_interest_rate=Decimal("0.0000"), payoff_quote=None,
            quote_remaining_installments=None,
        )

        estimate = debt_estimate(debt)

        self.assertEqual(estimate["settlement_estimate"], Decimal("1200.00"))
        self.assertEqual(estimate["last_installment_advance_estimate"], Decimal("100.00"))
        self.assertEqual(estimate["estimate_rate_percent"], Decimal("0.0000"))
