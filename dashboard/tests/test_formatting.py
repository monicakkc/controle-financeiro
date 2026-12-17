from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from dashboard.models import FinancialAccount, FinancialMovement
from dashboard.templatetags.formatting import brl, date_br


class FormattingFilterTests(TestCase):
    def test_brl_uses_brazilian_separators(self):
        self.assertEqual(brl(Decimal("3500")), "3.500,00")
        self.assertEqual(brl(Decimal("3500.5")), "3.500,50")
        self.assertEqual(brl(Decimal("1234567.89")), "1.234.567,89")
        self.assertEqual(brl(Decimal("-1234.56")), "-1.234,56")
        self.assertEqual(brl(Decimal("0")), "0,00")
        self.assertEqual(brl(Decimal("0.01")), "0,01")
        self.assertEqual(brl("120.00"), "120,00")

    def test_brl_handles_empty_and_invalid_values(self):
        self.assertEqual(brl(None), "—")
        self.assertEqual(brl(""), "—")
        self.assertEqual(brl("nao-numero"), "—")

    def test_date_br_renders_dd_mm_aaaa(self):
        self.assertEqual(date_br(date(2026, 12, 5)), "05/12/2026")
        self.assertEqual(date_br(datetime(2026, 12, 5, 13, 30)), "05/12/2026")
        self.assertEqual(date_br("2026-12-05"), "05/12/2026")
        self.assertEqual(date_br(None), "—")
        self.assertEqual(date_br(""), "—")


class Phase5TemplateTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="phase5-owner", password="qa-test-password")
        self.client.force_login(self.user)

    def test_money_is_rendered_with_thousand_separator(self):
        FinancialAccount.objects.create(
            user=self.user,
            name="Conta QA milhar",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("3500.00"),
            opening_date=date(2026, 1, 1),
        )

        response = self.client.get(reverse("account_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "R$ 3.500,00")
        self.assertNotContains(response, "3500.00")

    def test_text_entry_feature_was_removed(self):
        response = self.client.get(reverse("dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Lançar por texto")
        self.assertNotContains(response, 'id="lancar-por-texto"')
        self.assertNotContains(response, 'id="voice-toggle"')

    def test_accessibility_markup_is_present(self):
        account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta QA acessibilidade",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("100.00"),
            opening_date=date(2026, 1, 1),
        )
        FinancialMovement.objects.create(
            user=self.user,
            description="Lançamento QA acessibilidade",
            amount=Decimal("10.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 12, 10),
            account=account,
        )

        # Sem parâmetros, a lista redireciona para o mês corrente (a7b9134).
        response = self.client.get(reverse("movement_list"), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pular para o conteúdo")
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, 'scope="col"')
        self.assertContains(response, '<caption class="sr-only">Movimentações</caption>')

    def test_invalid_form_shows_error_summary(self):
        response = self.client.post(reverse("movement_create"), {"description": "Teste QA"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Confira os campos destacados")
        self.assertContains(response, 'class="form-error form-summary"')
