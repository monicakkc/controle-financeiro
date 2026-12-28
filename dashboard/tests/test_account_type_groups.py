"""Tipo 'Conta de aplicação' e agrupamento por tipo na Visão do mês."""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from dashboard.models import (
    CardInvoice,
    CardTransaction,
    Category,
    FinancialAccount,
    FinancialMovement,
    PaymentCard,
    PrepaidCardEntry,
)
from dashboard.services import dashboard_snapshot


class AccountTypeGroupsBase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="tipos-conta", password="qa-test-password")
        self.client.force_login(self.user)
        self.corrente = FinancialAccount.objects.create(
            user=self.user, name="Corrente QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("1000.00"), opening_date=date(2026, 1, 1),
        )
        self.aplicacao = FinancialAccount.objects.create(
            user=self.user, name="Aplicação QA",
            account_type=FinancialAccount.AccountType.INVESTMENT,
            opening_balance=Decimal("500.00"), opening_date=date(2026, 1, 1),
        )
        self.dinheiro = FinancialAccount.objects.create(
            user=self.user, name="Dinheiro QA",
            account_type=FinancialAccount.AccountType.CASH,
            opening_balance=Decimal("100.00"), opening_date=date(2026, 1, 1),
        )
        self._populate_movements()

    def _movement(self, description, amount, kind, account, when, **extra):
        return FinancialMovement.objects.create(
            user=self.user, description=description, amount=Decimal(amount),
            movement_type=kind, competence_date=when, account=account, **extra,
        )

    def _populate_movements(self):
        confirmed = FinancialMovement.Status.CONFIRMED
        self._movement("Salário QA", "200.00", FinancialMovement.MovementType.INCOME,
                       self.corrente, date(2026, 1, 10), status=confirmed,
                       settlement_date=date(2026, 1, 10))
        self._movement("Conta de luz QA", "50.00", FinancialMovement.MovementType.EXPENSE,
                       self.corrente, date(2026, 2, 5), status=confirmed,
                       settlement_date=date(2026, 2, 5))
        self._movement("Transferência para aplicação QA", "100.00",
                       FinancialMovement.MovementType.TRANSFER, self.corrente,
                       date(2026, 3, 10), status=confirmed,
                       settlement_date=date(2026, 3, 10), destination_account=self.aplicacao)
        # Fluxo de março por tipo de conta (para os cards do topo).
        self._movement("Rendimentos QA", "300.00", FinancialMovement.MovementType.INCOME,
                       self.aplicacao, date(2026, 3, 5), status=confirmed,
                       settlement_date=date(2026, 3, 5))
        self._movement("Mercado QA", "80.00", FinancialMovement.MovementType.EXPENSE,
                       self.corrente, date(2026, 3, 6), status=confirmed,
                       settlement_date=date(2026, 3, 6))
        self._movement("Taxa da aplicação QA", "25.00", FinancialMovement.MovementType.EXPENSE,
                       self.aplicacao, date(2026, 3, 7), status=confirmed,
                       settlement_date=date(2026, 3, 7))
        self._movement("Reembolso QA", "10.00", FinancialMovement.MovementType.REFUND,
                       self.corrente, date(2026, 3, 8), status=confirmed,
                       settlement_date=date(2026, 3, 8))
        expense_category = Category.objects.create(
            user=self.user, name="Despesa QA", kind=Category.Kind.EXPENSE
        )
        card = PaymentCard.objects.create(
            user=self.user, name="Cartão QA fluxo", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("2000.00"), closing_day=20, due_day=26,
            paying_account=self.corrente,
        )
        CardTransaction.objects.create(
            user=self.user, card=card, category=expense_category,
            description="Compra QA fluxo", amount=Decimal("60.00"),
            purchase_date=date(2026, 3, 9), installment_number=1, installment_count=1,
            status=CardTransaction.Status.CONFIRMED,
        )
        # Despesa prevista ainda em março entra só no projetado, não no atual.
        self._movement("Internet prevista QA", "20.00", FinancialMovement.MovementType.EXPENSE,
                       self.corrente, date(2026, 3, 20),
                       status=FinancialMovement.Status.PLANNED, due_date=date(2026, 3, 20))


class AccountTypeChoiceTests(AccountTypeGroupsBase):
    def test_new_investment_type_and_stable_bank_code(self):
        self.assertEqual(FinancialAccount.AccountType.BANK, "bank")
        self.assertEqual(FinancialAccount.AccountType.BANK.label, "Conta corrente")
        self.assertEqual(FinancialAccount.AccountType.INVESTMENT, "investment")
        self.assertEqual(FinancialAccount.AccountType.INVESTMENT.label, "Conta de aplicação")
        self.assertEqual(self.aplicacao.get_account_type_display(), "Conta de aplicação")

    def test_account_create_form_accepts_investment_type(self):
        response = self.client.get(reverse("account_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Conta de aplicação")
        self.assertContains(response, "Conta corrente")
        self.assertNotContains(response, "Conta bancária")

        response = self.client.post(reverse("account_create"), {
            "name": "Tesouro QA",
            "account_type": "investment",
            "opening_balance": "250.00",
            "opening_date": "2026-03-01",
        })
        self.assertEqual(response.status_code, 302)
        created = FinancialAccount.objects.get(user=self.user, name="Tesouro QA")
        self.assertEqual(created.account_type, FinancialAccount.AccountType.INVESTMENT)

    def test_account_edit_can_reclassify_bank_to_investment(self):
        response = self.client.post(reverse("account_edit", args=[self.corrente.pk]), {
            "name": "Corrente QA",
            "account_type": "investment",
            "opening_balance": "1000.00",
            "opening_date": "2026-01-01",
        })
        self.assertEqual(response.status_code, 302)
        self.corrente.refresh_from_db()
        self.assertEqual(self.corrente.account_type, FinancialAccount.AccountType.INVESTMENT)


class DashboardAccountGroupsTests(AccountTypeGroupsBase):
    def snapshot(self):
        return dashboard_snapshot(self.user, 2026, 3, as_of=date(2026, 3, 15))

    def test_groups_split_by_type_with_subtotals_and_consolidated_intact(self):
        snapshot = self.snapshot()
        groups = snapshot["account_groups"]
        self.assertEqual(
            [g["account_type"] for g in groups],
            ["bank", "investment", "cash"],
        )
        self.assertEqual(
            [g["label"] for g in groups],
            ["Conta corrente", "Conta de aplicação", "Dinheiro"],
        )
        by_type = {g["account_type"]: g for g in groups}

        corrente = by_type["bank"]
        self.assertEqual(corrente["count"], 1)
        self.assertEqual(corrente["previous_balance"], Decimal("1150.00"))
        # 1150 - 100 (transferência) - 80 (mercado) + 10 (reembolso) = 980.
        self.assertEqual(corrente["current_balance"], Decimal("980.00"))
        # Projetado: 980 - 20 (internet prevista) - 60 (fatura projetada com
        # vencimento 26/03, paga pela conta corrente).
        self.assertEqual(corrente["projected_balance"], Decimal("900.00"))

        aplicacao = by_type["investment"]
        self.assertEqual(aplicacao["previous_balance"], Decimal("500.00"))
        self.assertEqual(aplicacao["current_balance"], Decimal("875.00"))
        self.assertEqual(aplicacao["projected_balance"], Decimal("875.00"))

        dinheiro = by_type["cash"]
        self.assertEqual(dinheiro["current_balance"], Decimal("100.00"))

        # O consolidado continua sendo a soma dos grupos (a transferência
        # corrente→aplicação é neutra no total).
        self.assertEqual(snapshot["previous_balance"], Decimal("1750.00"))
        self.assertEqual(snapshot["consolidated_balance"], Decimal("1955.00"))
        self.assertEqual(snapshot["projected_consolidated_balance"], Decimal("1875.00"))
        self.assertEqual(
            sum((g["projected_balance"] for g in groups), Decimal("0.00")),
            snapshot["projected_consolidated_balance"],
        )

        # Fluxo do mês separado por tipo de conta nos cards do topo.
        self.assertEqual(snapshot["income"], Decimal("300.00"))
        self.assertEqual(snapshot["expenses"], Decimal("155.00"))
        self.assertEqual(snapshot["result"], Decimal("145.00"))
        self.assertEqual(
            [(b["bucket"], b["amount"]) for b in snapshot["income_breakdown"]],
            [("investment", Decimal("300.00"))],
        )
        self.assertEqual(
            [(b["bucket"], b["amount"]) for b in snapshot["expenses_breakdown"]],
            [
                ("bank", Decimal("70.00")),  # 80 de despesa - 10 de reembolso
                ("investment", Decimal("25.00")),
                ("cards", Decimal("60.00")),
            ],
        )
        self.assertEqual(snapshot["expenses_breakdown"][-1]["label"], "Cartões")
        self.assertEqual(
            [(b["bucket"], b["amount"]) for b in snapshot["result_breakdown"]],
            [
                ("bank", Decimal("-70.00")),
                ("investment", Decimal("275.00")),
                ("cards", Decimal("-60.00")),
            ],
        )
        # Cada separação soma o total do respectivo card.
        for breakdown_key, total_key in (
            ("income_breakdown", "income"),
            ("expenses_breakdown", "expenses"),
            ("result_breakdown", "result"),
        ):
            self.assertEqual(
                sum((b["amount"] for b in snapshot[breakdown_key]), Decimal("0.00")),
                snapshot[total_key],
            )

        # Fluxo do mês dentro de cada grupo (cards separados por tipo no topo).
        self.assertEqual(corrente["income"], Decimal("0.00"))
        self.assertEqual(corrente["expenses"], Decimal("70.00"))
        self.assertEqual(corrente["result"], Decimal("-70.00"))
        self.assertEqual(aplicacao["income"], Decimal("300.00"))
        self.assertEqual(aplicacao["expenses"], Decimal("25.00"))
        self.assertEqual(aplicacao["result"], Decimal("275.00"))
        self.assertEqual(dinheiro["income"], Decimal("0.00"))
        self.assertTrue(snapshot["cards_flow"]["visible"])
        self.assertEqual(snapshot["cards_flow"]["label"], "Cartões")
        self.assertEqual(snapshot["cards_flow"]["expenses"], Decimal("60.00"))
        self.assertEqual(snapshot["cards_flow"]["result"], Decimal("-60.00"))
        self.assertFalse(snapshot["no_account_flow"]["visible"])
        # Separação por cartão de crédito (só quem tem compra no mês).
        self.assertEqual(
            [(f["card_name"], f["expenses"], f["result"]) for f in snapshot["credit_card_flows"]],
            [("Cartão QA fluxo", Decimal("60.00"), Decimal("-60.00"))],
        )
        self.assertEqual(snapshot["credit_cards_result"], Decimal("-60.00"))
        self.assertEqual(snapshot["prepaid_card_flows"], [])

    def test_two_credit_cards_share_one_result_on_page(self):
        other_card = PaymentCard.objects.create(
            user=self.user, name="Itaú Smoke", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("5000.00"), closing_day=20, due_day=26,
            paying_account=self.corrente,
        )
        category = Category.objects.create(
            user=self.user, name="Outra despesa QA", kind=Category.Kind.EXPENSE
        )
        CardTransaction.objects.create(
            user=self.user, card=other_card, category=category, description="Compra Itaú QA",
            amount=Decimal("40.00"), purchase_date=date(2026, 3, 11),
            installment_number=1, installment_count=1,
            status=CardTransaction.Status.CONFIRMED,
        )
        snapshot = self.snapshot()
        self.assertEqual(
            [(f["card_name"], f["expenses"]) for f in snapshot["credit_card_flows"]],
            [("Cartão QA fluxo", Decimal("60.00")), ("Itaú Smoke", Decimal("40.00"))],
        )
        self.assertEqual(snapshot["credit_cards_result"], Decimal("-100.00"))

        response = self.client.get(f"{reverse('dashboard')}?mes=3&ano=2026")
        self.assertContains(response, 'aria-label="Cartões"', count=1)
        self.assertContains(response, "Itaú Smoke")
        self.assertContains(response, "R$ -100,00")

    def test_prepaid_card_flow_shows_balance_and_period_expenses(self):
        card = PaymentCard.objects.create(
            user=self.user, name="Vale Alimentação QA", card_type=PaymentCard.CardType.PREPAID,
        )
        category = Category.objects.create(
            user=self.user, name="Alimentação pré-pago QA", kind=Category.Kind.EXPENSE
        )
        confirmed = PrepaidCardEntry.Status.CONFIRMED

        def entry(kind, amount, when, **extra):
            return PrepaidCardEntry.objects.create(
                user=self.user, card=card, entry_type=kind, description="QA pré-pago",
                amount=Decimal(amount), event_date=when, status=confirmed, **extra,
            )

        entry(PrepaidCardEntry.EntryType.OPENING, "200.00", date(2026, 2, 1))
        entry(PrepaidCardEntry.EntryType.LOAD, "50.00", date(2026, 3, 2), account=self.corrente)
        entry(PrepaidCardEntry.EntryType.PURCHASE, "30.00", date(2026, 3, 5), category=category)

        snapshot = dashboard_snapshot(self.user, 2026, 3, as_of=date(2026, 3, 15))
        flows = snapshot["prepaid_card_flows"]
        self.assertEqual(len(flows), 1)
        self.assertEqual(flows[0]["card_name"], "Vale Alimentação QA")
        self.assertEqual(flows[0]["balance"], Decimal("220.00"))
        self.assertEqual(flows[0]["expenses"], Decimal("30.00"))
        self.assertEqual(flows[0]["result"], Decimal("-30.00"))
        # Crédito por cartão + pré-pago por cartão recompõem o bucket Cartões.
        self.assertEqual(
            sum((f["expenses"] for f in snapshot["credit_card_flows"]), Decimal("0.00"))
            + sum((f["expenses"] for f in flows), Decimal("0.00")),
            snapshot["cards_flow"]["expenses"],
        )

    def test_credit_flow_follows_invoice_closing_not_purchase_month(self):
        # Fatura de março já fechada (fecha dia 20, vence 26) por R$ 60.
        card = PaymentCard.objects.get(user=self.user, name="Cartão QA fluxo")
        CardInvoice.objects.create(
            user=self.user, card=card,
            period_start=date(2026, 2, 21), closing_date=date(2026, 3, 20),
            due_date=date(2026, 3, 26), amount=Decimal("60.00"),
        )
        # Compra DEPOIS do fechamento (25/03): entra na fatura de abril.
        category = Category.objects.get(user=self.user, name="Despesa QA")
        CardTransaction.objects.create(
            user=self.user, card=card, category=category, description="Compra pós-fechamento QA",
            amount=Decimal("45.00"), purchase_date=date(2026, 3, 25),
            installment_number=1, installment_count=1,
            status=CardTransaction.Status.CONFIRMED,
        )
        march = self.snapshot()
        self.assertEqual(
            [(f["card_name"], f["expenses"]) for f in march["credit_card_flows"]],
            [("Cartão QA fluxo", Decimal("60.00"))],
        )
        self.assertEqual(march["credit_cards_result"], Decimal("-60.00"))

        april = dashboard_snapshot(self.user, 2026, 4, as_of=date(2026, 4, 15))
        self.assertEqual(
            [(f["card_name"], f["expenses"]) for f in april["credit_card_flows"]],
            [("Cartão QA fluxo", Decimal("45.00"))],
        )

    def test_dashboard_page_renders_groups_and_subtotals(self):
        response = self.client.get(f"{reverse('dashboard')}?mes=3&ano=2026")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Conta corrente")
        self.assertContains(response, "Conta de aplicação")
        self.assertContains(response, "Subtotal · Conta corrente")
        self.assertContains(response, "Subtotal · Conta de aplicação")
        groups = response.context["account_groups"]
        self.assertEqual([g["label"] for g in groups][0], "Conta corrente")
        content = response.content.decode()
        self.assertLess(content.index("Conta corrente"), content.index("Conta de aplicação"))
        # Cards do topo: uma seção por tipo, sem total somado entre tipos.
        self.assertContains(response, "account-type-section")
        self.assertContains(response, "account-type-heading")
        self.assertNotContains(response, "Saldo atual consolidado")
        self.assertEqual(response.context["account_groups"][0]["result"], Decimal("-70.00"))
        self.assertEqual(response.context["account_groups"][1]["result"], Decimal("275.00"))
        self.assertEqual(response.context["cards_flow"]["expenses"], Decimal("60.00"))
        self.assertContains(response, "R$ 275,00")
        # Pendências entra na última grade de cartões (uma única vez).
        self.assertContains(response, "Ver pendências", count=1)
        # Despesas (realizadas e de cartões) aparecem em vinho.
        self.assertContains(response, 'class="expense-value">R$ 60,00</strong>')
        self.assertContains(response, "Cartão QA fluxo")
        self.assertLess(content.index("Cartão QA fluxo"), content.index("Ver pendências"))
        self.assertNotContains(response, "Lançar por texto")

    def test_only_present_types_form_groups_and_users_are_isolated(self):
        other = get_user_model().objects.create_user(username="tipos-outro", password="qa-test-password")
        FinancialAccount.objects.create(
            user=other, name="Só dinheiro", account_type=FinancialAccount.AccountType.CASH,
            opening_balance=Decimal("42.00"), opening_date=date(2026, 1, 1),
        )
        snapshot = dashboard_snapshot(other, 2026, 3, as_of=date(2026, 3, 15))
        self.assertEqual([g["account_type"] for g in snapshot["account_groups"]], ["cash"])
        self.assertEqual(snapshot["account_groups"][0]["current_balance"], Decimal("42.00"))
        self.assertEqual(snapshot["consolidated_balance"], Decimal("42.00"))
