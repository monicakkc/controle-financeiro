from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dashboard.models import (
    CardTransaction,
    Category,
    FinancialAccount,
    FinancialMovement,
    MonthlyBudget,
    PaymentCard,
)
from dashboard.services import (
    balance_evolution,
    budget_vs_actual,
    category_distribution,
    charts_snapshot,
    financial_report_snapshot,
    monthly_series,
)


class ChartsSeriesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="charts-owner", password="qa-test-password")
        self.other = User.objects.create_user(username="charts-other", password="qa-test-password")
        self.checking = FinancialAccount.objects.create(
            user=self.user,
            name="Conta charts QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.savings = FinancialAccount.objects.create(
            user=self.user,
            name="Reserva charts QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.other_account = FinancialAccount.objects.create(
            user=self.other,
            name="Conta outro charts",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.food = Category.objects.create(user=self.user, name="Mercado charts", kind=Category.Kind.EXPENSE)
        self.salary = Category.objects.create(user=self.user, name="Salário charts", kind=Category.Kind.INCOME)
        self.card = PaymentCard.objects.create(
            user=self.user,
            name="Crédito charts",
            card_type=PaymentCard.CardType.CREDIT,
            closing_day=20,
            due_day=26,
            paying_account=self.checking,
        )
        self.other_card = PaymentCard.objects.create(
            user=self.user,
            name="Crédito reserva charts",
            card_type=PaymentCard.CardType.CREDIT,
            closing_day=20,
            due_day=26,
            paying_account=self.savings,
        )

    def _movement(self, **overrides):
        data = {
            "user": self.user,
            "description": "Movimento charts QA",
            "amount": Decimal("10.00"),
            "movement_type": FinancialMovement.MovementType.EXPENSE,
            "status": FinancialMovement.Status.CONFIRMED,
            "competence_date": date(2026, 12, 5),
            "settlement_date": date(2026, 12, 6),
            "account": self.checking,
            "category": self.food,
        }
        data.update(overrides)
        return FinancialMovement.objects.create(**data)

    def _card_purchase(self, amount, purchase_date, card=None, category=None, user=None):
        return CardTransaction.objects.create(
            user=user or self.user,
            card=card or self.card,
            category=category or self.food,
            description="Compra charts QA",
            amount=Decimal(amount),
            purchase_date=purchase_date,
            status=CardTransaction.Status.CONFIRMED,
        )

    def test_series_matches_current_report_definitions(self):
        self._movement(
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            amount=Decimal("1000.00"),
        )
        self._movement(amount=Decimal("200.00"))
        self._movement(
            movement_type=FinancialMovement.MovementType.REFUND,
            amount=Decimal("50.00"),
            description="Estorno charts QA",
        )
        self._card_purchase("80.00", date(2026, 12, 10))

        series = monthly_series(self.user, 2026, 12, months=12)
        december = series[-1]
        self.assertEqual(december["income"], Decimal("1000.00"))
        self.assertEqual(december["expenses"], Decimal("230.00"))
        self.assertEqual(december["result"], Decimal("770.00"))

        report = financial_report_snapshot(self.user, 2026, 12)
        trend_december = [item for item in report["trend"] if item["label"] == "Dez 26"][0]
        self.assertEqual(trend_december["income"], december["income"])
        self.assertEqual(trend_december["expenses"], december["expenses"])

        distribution = category_distribution(self.user, 2026, 12)
        self.assertEqual(distribution["total_income"], Decimal("1000.00"))
        self.assertEqual(distribution["total_expenses"], Decimal("230.00"))
        self.assertEqual(distribution["expenses"][0]["category_name"], "Mercado charts")
        self.assertEqual(distribution["expenses"][0]["percent"], 100.0)

    def test_empty_months_and_year_boundary(self):
        self._movement(
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            competence_date=date(2026, 2, 10),
            settlement_date=date(2026, 2, 11),
            amount=Decimal("10.00"),
        )

        series = monthly_series(self.user, 2026, 2, months=3)

        self.assertEqual([row["label"] for row in series], ["12/2025", "01/2026", "02/2026"])
        self.assertEqual(series[0]["income"], Decimal("0.00"))
        self.assertEqual(series[0]["result"], Decimal("0.00"))
        self.assertEqual(series[-1]["income"], Decimal("10.00"))
        self.assertEqual(series[-1]["cumulative_result"], Decimal("10.00"))

    def test_negative_month_when_refunds_exceed_expenses(self):
        self._movement(amount=Decimal("50.00"))
        self._movement(
            movement_type=FinancialMovement.MovementType.REFUND,
            amount=Decimal("80.00"),
        )

        december = monthly_series(self.user, 2026, 12, months=1)[0]
        distribution = category_distribution(self.user, 2026, 12)

        self.assertEqual(december["expenses"], Decimal("-30.00"))
        self.assertEqual(december["result"], Decimal("30.00"))
        self.assertEqual(distribution["expenses"][0]["amount"], Decimal("-30.00"))

    def test_account_card_and_category_filters(self):
        self._movement(amount=Decimal("100.00"))
        self._movement(description="Despesa reserva QA", account=self.savings, amount=Decimal("40.00"))
        self._movement(
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            amount=Decimal("500.00"),
        )
        self._card_purchase("70.00", date(2026, 12, 10))
        self._card_purchase("30.00", date(2026, 12, 11), card=self.other_card)

        everything = monthly_series(self.user, 2026, 12, months=1)[0]
        self.assertEqual(everything["income"], Decimal("500.00"))
        self.assertEqual(everything["expenses"], Decimal("240.00"))

        by_account = monthly_series(self.user, 2026, 12, months=1, account=self.checking)[0]
        self.assertEqual(by_account["income"], Decimal("500.00"))
        self.assertEqual(by_account["expenses"], Decimal("170.00"))

        by_card = monthly_series(self.user, 2026, 12, months=1, card=self.card)[0]
        self.assertEqual(by_card["income"], Decimal("0.00"))
        self.assertEqual(by_card["expenses"], Decimal("70.00"))

        by_category = monthly_series(self.user, 2026, 12, months=1, category=self.food)[0]
        self.assertEqual(by_category["income"], Decimal("0.00"))
        self.assertEqual(by_category["expenses"], Decimal("240.00"))

    def test_balance_evolution_uses_month_end_balances(self):
        self._movement(
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            competence_date=date(2026, 2, 9),
            settlement_date=date(2026, 2, 10),
            amount=Decimal("50.00"),
        )
        self._movement(
            competence_date=date(2026, 3, 4),
            settlement_date=date(2026, 3, 5),
            amount=Decimal("20.00"),
        )

        rows = balance_evolution(self.user, 2026, 3, months=3, account=self.checking)

        self.assertEqual([row["label"] for row in rows], ["01/2026", "02/2026", "03/2026"])
        self.assertEqual([row["balance"] for row in rows], [Decimal("500.00"), Decimal("550.00"), Decimal("530.00")])

    def test_budget_vs_actual_over_100_percent(self):
        MonthlyBudget.objects.create(
            user=self.user, category=self.food, year=2026, month=12, amount=Decimal("100.00")
        )
        self._movement(amount=Decimal("150.00"))

        result = budget_vs_actual(self.user, 2026, 12)
        food = next(row for row in result["rows"] if row["category_name"] == "Mercado charts")

        self.assertEqual(food["planned"], Decimal("100.00"))
        self.assertEqual(food["actual"], Decimal("150.00"))
        self.assertEqual(food["percent"], 150.0)
        self.assertEqual(food["width"], 100.0)

    def test_snapshot_comparison_against_previous_periods(self):
        self._movement(
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            competence_date=date(2026, 11, 5),
            settlement_date=date(2026, 11, 6),
            amount=Decimal("100.00"),
        )
        self._movement(
            movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
            amount=Decimal("200.00"),
        )

        snapshot = charts_snapshot(self.user, 2026, 12)
        comparison = snapshot["comparison"]

        self.assertEqual(comparison["current"]["label"], "12/2026")
        self.assertEqual(comparison["previous_month"]["label"], "11/2026")
        self.assertEqual(comparison["previous_year"]["label"], "12/2025")
        self.assertEqual(comparison["income_delta_month"], 100.0)
        self.assertIsNone(comparison["income_delta_year"])
        self.assertEqual(len(snapshot["series"]), 12)
        self.assertIn("points", snapshot["balance_chart"])


class FinancialChartsViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="charts-view-owner", password="qa-test-password")
        self.other = User.objects.create_user(username="charts-view-other", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta view charts",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.other_account = FinancialAccount.objects.create(
            user=self.other,
            name="Conta view outro charts",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.salary = Category.objects.create(user=self.user, name="Salário view", kind=Category.Kind.INCOME)
        FinancialMovement.objects.create(
            user=self.user,
            description="Receita dezembro QA",
            amount=Decimal("1000.00"),
            movement_type=FinancialMovement.MovementType.INCOME,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 12, 5),
            settlement_date=date(2026, 12, 6),
            account=self.account,
            category=self.salary,
        )
        FinancialMovement.objects.create(
            user=self.other,
            description="Segredo graficos QA",
            amount=Decimal("9999.00"),
            movement_type=FinancialMovement.MovementType.INCOME,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 12, 5),
            settlement_date=date(2026, 12, 6),
            account=self.other_account,
        )
        self.client.force_login(self.user)

    def test_page_renders_svg_tables_and_comparison(self):
        response = self.client.get(reverse("financial_charts"), {"mes": 12, "ano": 2026})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<svg")
        # Coordenadas SVG devem usar ponto decimal (invariante), nunca vírgula localizada.
        self.assertContains(response, 'height="110.0"')
        self.assertNotContains(response, 'height="110,0"')
        self.assertContains(response, "Últimos 12 meses")
        self.assertContains(response, "Comparação")
        self.assertContains(response, "Ver dados da tendência em tabela")
        self.assertContains(response, "R$ 1.000,00")
        self.assertContains(response, "Evolução do saldo")
        self.assertContains(response, "Projeção × realizado")
        self.assertNotContains(response, "Segredo graficos QA")

    def test_invalid_params_fall_back_and_anonymous_redirects(self):
        response = self.client.get(
            reverse("financial_charts"),
            {"mes": 13, "ano": "abc", "conta": "invalido", "cartao": "invalido", "categoria": "invalido"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["period_month"], timezone.localdate().month)
        self.assertEqual(response.context["selected_account"], "")

        self.client.logout()
        anonymous = self.client.get(reverse("financial_charts"))
        self.assertEqual(anonymous.status_code, 302)

    def test_csv_export_contains_series_and_distribution(self):
        response = self.client.get(
            reverse("financial_charts_csv"),
            {"mes": 12, "ano": 2026},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/csv"))
        self.assertIn("graficos-2026-12.csv", response["Content-Disposition"])
        content = response.content.decode("utf-8-sig")
        self.assertIn("Série mensal", content)
        self.assertIn("12/2026", content)
        self.assertIn("1.000,00", content)
        self.assertIn("Evolução do saldo", content)
        self.assertIn("Distribuição de despesas", content)
