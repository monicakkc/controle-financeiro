from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from dashboard.models import (
    CardInvoice,
    CardInvoicePayment,
    Category,
    CsvImportBatch,
    Debt,
    DebtPayment,
    FinancialAccount,
    FinancialGoal,
    FinancialMovement,
    GoalContribution,
    MonthlyBudget,
    PaymentCard,
)
from dashboard.services import account_reconciliation, dashboard_snapshot, pending_summary, upcoming_obligations


class UpcomingObligationsTests(TestCase):
    def setUp(self):
        self.as_of = date(2026, 12, 14)
        User = get_user_model()
        self.user = User.objects.create_user(username="oblig-owner", password="qa-test-password")
        self.other = User.objects.create_user(username="oblig-other", password="qa-test-password")
        self.checking = FinancialAccount.objects.create(
            user=self.user,
            name="Conta corrente QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.savings = FinancialAccount.objects.create(
            user=self.user,
            name="Reserva QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.other_account = FinancialAccount.objects.create(
            user=self.other,
            name="Conta do outro QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.food = Category.objects.create(user=self.user, name="Mercado QA", kind=Category.Kind.EXPENSE)
        self.salary = Category.objects.create(user=self.user, name="Salário QA", kind=Category.Kind.INCOME)

    def _movement(self, **overrides):
        data = {
            "user": self.user,
            "description": "Movimentação QA",
            "amount": Decimal("10.00"),
            "movement_type": FinancialMovement.MovementType.EXPENSE,
            "status": FinancialMovement.Status.PLANNED,
            "competence_date": date(2026, 12, 10),
            "account": self.checking,
            "category": self.food,
        }
        data.update(overrides)
        return FinancialMovement.objects.create(**data)

    def _by_kind(self, result, kind):
        return [entry for entry in result["entries"] if entry["kind"] == kind]

    def test_window_includes_overdue_and_excludes_far_and_cancelled(self):
        self._movement(description="Conta vencida QA", amount=Decimal("40.00"), due_date=date(2026, 12, 1))
        self._movement(
            description="Salário a receber QA",
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            status=FinancialMovement.Status.PENDING,
            amount=Decimal("1000.00"),
            due_date=date(2026, 12, 28),
        )
        self._movement(description="Longe demais QA", due_date=date(2027, 2, 1))
        self._movement(
            description="Cancelada QA",
            status=FinancialMovement.Status.CANCELLED,
            due_date=date(2026, 12, 20),
        )

        result = upcoming_obligations(self.user, self.as_of, days=30)
        titles = {entry["title"] for entry in result["entries"]}

        self.assertIn("Conta vencida QA", titles)
        self.assertIn("Salário a receber QA", titles)
        self.assertNotIn("Longe demais QA", titles)
        self.assertNotIn("Cancelada QA", titles)

        overdue = [e for e in result["entries"] if e["title"] == "Conta vencida QA"][0]
        self.assertEqual(overdue["alert"], "overdue")
        self.assertTrue(overdue["overdue"])
        income = [e for e in result["entries"] if e["title"] == "Salário a receber QA"][0]
        self.assertEqual(income["alert"], "due_30")

        self.assertEqual(result["payable_total"], Decimal("40.00"))
        self.assertEqual(result["overdue_total"], Decimal("40.00"))
        self.assertEqual(result["receivable_total"], Decimal("1000.00"))
        self.assertEqual(result["as_of"], self.as_of)
        self.assertEqual(result["horizon"], date(2027, 1, 13))

    def test_open_invoice_included_paid_and_voided_excluded(self):
        card = PaymentCard.objects.create(
            user=self.user,
            name="Crédito QA",
            card_type=PaymentCard.CardType.CREDIT,
            closing_day=20,
            due_day=26,
            paying_account=self.checking,
        )
        open_invoice = CardInvoice.objects.create(
            user=self.user, card=card, period_start=date(2026, 11, 21),
            closing_date=date(2026, 12, 10), due_date=date(2026, 12, 26), amount=Decimal("120.00"),
        )
        paid_invoice = CardInvoice.objects.create(
            user=self.user, card=card, period_start=date(2026, 10, 21),
            closing_date=date(2026, 11, 20), due_date=date(2026, 11, 26), amount=Decimal("80.00"),
        )
        CardInvoicePayment.objects.create(
            user=self.user, invoice=paid_invoice, account=self.checking,
            amount=Decimal("80.00"), paid_date=date(2026, 11, 25),
        )
        CardInvoice.objects.create(
            user=self.user, card=card, period_start=date(2026, 9, 21),
            closing_date=date(2026, 10, 20), due_date=date(2026, 10, 26),
            amount=Decimal("60.00"), is_cancelled=True,
        )

        result = upcoming_obligations(self.user, self.as_of, days=30)
        invoices = self._by_kind(result, "invoice")

        self.assertEqual(len(invoices), 1)
        self.assertEqual(invoices[0]["amount"], Decimal("120.00"))
        self.assertEqual(invoices[0]["date"], date(2026, 12, 26))
        self.assertIn(f"mes=12&ano=2026", invoices[0]["url"])
        self.assertEqual(open_invoice.due_date, invoices[0]["date"])

    def test_debt_and_goal_movements_are_not_duplicated(self):
        debt = Debt.objects.create(
            user=self.user, name="Dívida QA", creditor="Credor QA",
            current_balance=Decimal("200.00"), monthly_payment=Decimal("50.00"),
            remaining_installments=4, next_due_date=date(2026, 12, 20),
        )
        debt_movement = self._movement(
            description="Pagamento de dívida · Dívida QA", amount=Decimal("50.00"), due_date=date(2026, 12, 20),
        )
        DebtPayment.objects.create(
            user=self.user, debt=debt, account=self.checking, category=self.food,
            movement=debt_movement, date=date(2026, 12, 20), amount=Decimal("50.00"),
            status=DebtPayment.Status.PLANNED,
        )

        goal = FinancialGoal.objects.create(
            user=self.user, name="Objetivo QA", reserve_account=self.savings,
            target_amount=Decimal("300.00"), initial_saved=Decimal("0.00"),
        )
        goal_movement = self._movement(
            description="Movimento do aporte QA",
            movement_type=FinancialMovement.MovementType.TRANSFER,
            account=self.checking, destination_account=self.savings, category=None,
            amount=Decimal("25.00"), due_date=date(2026, 12, 22),
        )
        GoalContribution.objects.create(
            user=self.user, goal=goal, source_account=self.checking, movement=goal_movement,
            date=date(2026, 12, 22), direction=GoalContribution.Direction.DEPOSIT,
            amount=Decimal("25.00"), status=GoalContribution.Status.PLANNED,
        )

        result = upcoming_obligations(self.user, self.as_of, days=30)
        titles = [entry["title"] for entry in result["entries"]]

        self.assertEqual(len(self._by_kind(result, "debt_payment")), 1)
        self.assertEqual(len(self._by_kind(result, "goal_contribution")), 1)
        self.assertNotIn("Pagamento de dívida · Dívida QA", titles)
        self.assertNotIn("Movimento do aporte QA", titles)

    def test_unsettled_import_review_and_budget_over_alerts(self):
        self._movement(
            description="Confirmada sem liquidação QA",
            status=FinancialMovement.Status.CONFIRMED,
            settlement_date=None,
            category=None,
            competence_date=date(2026, 12, 5),
            due_date=date(2026, 12, 10),
        )
        CsvImportBatch.objects.create(
            user=self.user, account=self.checking, file_name="extrato-qa.csv", row_count=12,
        )
        MonthlyBudget.objects.create(
            user=self.user, category=self.food, year=2026, month=12, amount=Decimal("100.00"),
        )
        self._movement(
            description="Mercado estourado QA",
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 12, 3),
            settlement_date=date(2026, 12, 4),
            amount=Decimal("150.00"),
        )

        result = upcoming_obligations(self.user, self.as_of, days=30)

        unsettled = self._by_kind(result, "unsettled")
        self.assertEqual([e["title"] for e in unsettled], ["Confirmada sem liquidação QA"])

        imports = self._by_kind(result, "import_review")
        self.assertEqual(len(imports), 1)
        self.assertEqual(imports[0]["title"], "extrato-qa.csv")
        self.assertEqual(imports[0]["amount"], Decimal("12"))

        budget_alerts = self._by_kind(result, "budget_over")
        self.assertEqual(len(budget_alerts), 1)
        self.assertEqual(budget_alerts[0]["amount"], Decimal("50.00"))
        self.assertEqual(budget_alerts[0]["alert_label"], "Orçamento acima de 100%")

    def test_negative_projection_alert(self):
        low_account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta baixa QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("100.00"),
            opening_date=date(2026, 1, 1),
        )
        self._movement(
            description="Compra grande QA",
            account=low_account,
            amount=Decimal("150.00"),
            due_date=date(2026, 12, 20),
        )

        result = upcoming_obligations(self.user, self.as_of, days=30)
        negative = self._by_kind(result, "negative_projection")

        self.assertEqual(len(negative), 1)
        self.assertEqual(negative[0]["title"], "Conta baixa QA")
        self.assertEqual(negative[0]["amount"], Decimal("50.00"))

    def test_reconciliation_matches_dashboard_balance(self):
        self._movement(
            description="Receita liquidada QA",
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 1, 9),
            settlement_date=date(2026, 1, 10),
            amount=Decimal("100.00"),
        )
        self._movement(
            description="Despesa liquidada QA",
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 1, 14),
            settlement_date=date(2026, 1, 15),
            amount=Decimal("30.00"),
        )
        self._movement(description="Pendente QA", amount=Decimal("20.00"), due_date=date(2026, 12, 20))

        reconciliation = account_reconciliation(self.user, self.as_of)
        row = next(r for r in reconciliation["rows"] if r["account"].pk == self.checking.pk)

        self.assertEqual(row["opening"], Decimal("500.00"))
        self.assertEqual(row["entries"], Decimal("100.00"))
        self.assertEqual(row["exits"], Decimal("30.00"))
        self.assertEqual(row["balance"], Decimal("570.00"))
        self.assertEqual(row["pending_count"], 1)
        self.assertEqual(row["pending_total"], Decimal("20.00"))

        snapshot = dashboard_snapshot(self.user, 2026, 12, self.as_of)
        dashboard_balance = next(
            r["balance"] for r in snapshot["account_rows"] if r["account"].pk == self.checking.pk
        )
        self.assertEqual(row["balance"], dashboard_balance)

    def test_pending_summary_is_operational_only(self):
        self._movement(description="Vencida resumo QA", amount=Decimal("40.00"), due_date=date(2026, 12, 1))
        self._movement(
            description="Receita resumo QA",
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            amount=Decimal("200.00"),
            due_date=date(2026, 12, 28),
        )

        summary = pending_summary(self.user, self.as_of, days=30)

        self.assertEqual(summary["count"], 2)
        self.assertEqual(summary["overdue_count"], 1)
        self.assertEqual(summary["overdue_total"], Decimal("40.00"))
        self.assertEqual(summary["payable_total"], Decimal("40.00"))
        self.assertEqual(summary["receivable_total"], Decimal("200.00"))


class PendingObligationsViewTests(TestCase):
    def setUp(self):
        self.as_of = date(2026, 12, 14)
        User = get_user_model()
        self.user = User.objects.create_user(username="oblig-view-owner", password="qa-test-password")
        self.other = User.objects.create_user(username="oblig-view-other", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta view QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.other_account = FinancialAccount.objects.create(
            user=self.other,
            name="Conta view outro",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.overdue = FinancialMovement.objects.create(
            user=self.user,
            description="Conta vencida QA",
            amount=Decimal("40.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.PLANNED,
            competence_date=date(2026, 11, 28),
            due_date=date(2026, 12, 1),
            account=self.account,
        )
        FinancialMovement.objects.create(
            user=self.other,
            description="Segredo do outro QA",
            amount=Decimal("99.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.PLANNED,
            competence_date=date(2026, 12, 1),
            due_date=date(2026, 12, 2),
            account=self.other_account,
        )
        self.client.force_login(self.user)

    def test_page_lists_overdue_with_origin_link_and_menu_badge(self):
        response = self.client.get(reverse("pending_obligations"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pendências")
        self.assertContains(response, "Conta vencida QA")
        self.assertContains(response, "Vencido")
        self.assertContains(response, reverse("movement_edit", args=[self.overdue.pk]))
        self.assertContains(response, "menu-badge")
        self.assertContains(response, '<caption class="sr-only">Pendências encontradas</caption>')
        self.assertContains(response, "Conciliação por conta")
        self.assertNotContains(response, "Segredo do outro QA")

    def test_overdue_only_and_invalid_days_fallback(self):
        response = self.client.get(reverse("pending_obligations"), {"vencidas": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Conta vencida QA")

        response = self.client.get(reverse("pending_obligations"), {"dias": "abc"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["days"], 30)

    def test_other_user_sees_only_own_items(self):
        self.client.force_login(self.other)

        response = self.client.get(reverse("pending_obligations"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Segredo do outro QA")
        self.assertNotContains(response, "Conta vencida QA")

    def test_anonymous_is_redirected_to_login(self):
        self.client.logout()

        response = self.client.get(reverse("pending_obligations"))

        self.assertEqual(response.status_code, 302)
