"""Correções da rodada QA de usuário novo (F02–F11, 2026-12-14)."""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from dashboard.card_services import prepaid_card_balance
from dashboard.forms import (
    CardPurchaseForm,
    FinancialMovementForm,
    PrepaidCardEntryForm,
    RegistrationForm,
)
from dashboard.models import (
    CardPurchase,
    CardTransaction,
    Category,
    CsvImportBatch,
    FinancialAccount,
    FinancialAccountAudit,
    FinancialMovement,
    MonthlyBudget,
    PaymentCard,
    PrepaidCardEntry,
)
from dashboard.movement_filters import filter_movements
from dashboard.services import _delta_percent, dashboard_snapshot, monthly_budget_snapshot
from dashboard.views import _preview_csv_batch


class QACorrecoesBase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.today = timezone.localdate()
        self.user = User.objects.create_user(username="qa-correcoes", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user, name="Conta QA", account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"), opening_date=date(2026, 1, 1),
        )
        self.expense_category = Category.objects.create(
            user=self.user, name="Despesa QA", kind=Category.Kind.EXPENSE
        )
        self.income_category = Category.objects.create(
            user=self.user, name="Receita QA", kind=Category.Kind.INCOME
        )

    def add_movement(self, *, kind, amount, status, day=8, **extra):
        return FinancialMovement.objects.create(
            user=self.user, description="Movimento QA", amount=Decimal(amount),
            movement_type=kind, status=status,
            competence_date=date(2026, 6, day), settlement_date=date(2026, 6, day),
            account=self.account, **extra,
        )


class MovementTotalsTests(QACorrecoesBase):
    """F02: totais do filtro não misturam cancelados nem previstos por padrão."""

    def test_cancelled_and_planned_do_not_pollute_default_totals(self):
        self.add_movement(kind=FinancialMovement.MovementType.EXPENSE, amount="100.00",
                          status=FinancialMovement.Status.CONFIRMED, category=self.expense_category)
        self.add_movement(kind=FinancialMovement.MovementType.EXPENSE, amount="50.00",
                          status=FinancialMovement.Status.PLANNED, category=self.expense_category)
        self.add_movement(kind=FinancialMovement.MovementType.EXPENSE, amount="10.00",
                          status=FinancialMovement.Status.CANCELLED, category=self.expense_category)

        _, _, totals, _ = filter_movements(self.user, {})
        self.assertEqual(totals["count"], 3)
        self.assertEqual(totals["expenses"], Decimal("100.00"))

        _, _, planned_totals, _ = filter_movements(self.user, {"situacao": "planned"})
        self.assertEqual(planned_totals["expenses"], Decimal("50.00"))

        _, _, cancelled_totals, _ = filter_movements(self.user, {"situacao": "cancelled"})
        self.assertEqual(cancelled_totals["count"], 1)
        self.assertEqual(cancelled_totals["expenses"], Decimal("0.00"))


class AdjustmentDirectionTests(QACorrecoesBase):
    """F04: ajuste de saldo com direção entra no saldo; legado continua sinalizado."""

    def test_directional_adjustments_change_balance_and_legacy_ones_do_not(self):
        self.add_movement(
            kind=FinancialMovement.MovementType.ADJUSTMENT, amount="40.00",
            status=FinancialMovement.Status.CONFIRMED,
            adjustment_direction=FinancialMovement.AdjustmentDirection.INCREASE,
        )
        self.add_movement(
            kind=FinancialMovement.MovementType.ADJUSTMENT, amount="15.00",
            status=FinancialMovement.Status.CONFIRMED, day=9,
            adjustment_direction=FinancialMovement.AdjustmentDirection.DECREASE,
        )
        # Registro legado: criado via ORM (sem clean), sem direção.
        self.add_movement(
            kind=FinancialMovement.MovementType.ADJUSTMENT, amount="999.00",
            status=FinancialMovement.Status.CONFIRMED, day=10,
        )

        snapshot = dashboard_snapshot(self.user, 2026, 6, as_of=date(2026, 6, 30))
        balance = {row["account"].pk: row["balance"] for row in snapshot["account_rows"]}[self.account.pk]
        self.assertEqual(balance, Decimal("525.00"))
        self.assertEqual(snapshot["adjustment_count"], 1)

    def test_form_requires_direction_for_adjustment(self):
        form = FinancialMovementForm(
            {
                "description": "Ajuste QA", "movement_type": "adjustment", "amount": "10.00",
                "competence_date": "2026-06-08", "settlement_date": "2026-06-08",
                "account": str(self.account.pk), "status": "confirmed",
            },
            user=self.user,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("adjustment_direction", form.errors)

    def test_form_requires_account_for_adjustment(self):
        form = FinancialMovementForm(
            {
                "description": "Ajuste QA", "movement_type": "adjustment", "amount": "10.00",
                "adjustment_direction": "increase",
                "competence_date": "2026-06-08", "settlement_date": "2026-06-08",
                "status": "confirmed",
            },
            user=self.user,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("account", form.errors)

    def test_confirmed_adjustment_defaults_settlement_to_competence(self):
        form = FinancialMovementForm(
            {
                "description": "Ajuste QA", "movement_type": "adjustment", "amount": "10.00",
                "adjustment_direction": "increase",
                "competence_date": "2026-06-08",
                "account": str(self.account.pk), "status": "confirmed",
            },
            user=self.user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["settlement_date"], date(2026, 6, 8))

    def test_planned_adjustment_keeps_empty_settlement(self):
        form = FinancialMovementForm(
            {
                "description": "Ajuste QA", "movement_type": "adjustment", "amount": "10.00",
                "adjustment_direction": "decrease",
                "competence_date": "2026-06-08",
                "account": str(self.account.pk), "status": "planned",
            },
            user=self.user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["settlement_date"])

    def test_transfer_same_account_shows_single_message(self):
        """F10: nada de mensagens duplicadas de transferência no formulário."""
        form = FinancialMovementForm(
            {
                "description": "Transf QA", "movement_type": "transfer", "amount": "10.00",
                "competence_date": "2026-06-08", "settlement_date": "2026-06-08",
                "account": str(self.account.pk), "destination_account": str(self.account.pk),
                "status": "confirmed",
            },
            user=self.user,
        )
        self.assertFalse(form.is_valid())
        self.assertEqual(len(form.errors["destination_account"]), 1)


class LimitAndBalanceGuardTests(QACorrecoesBase):
    """F03: saldo pré-pago e limite de crédito passam a ser respeitados."""

    def setUp(self):
        super().setUp()
        self.first_of_month = self.today.replace(day=1)
        self.prepaid = PaymentCard.objects.create(
            user=self.user, name="Pré-pago QA", card_type=PaymentCard.CardType.PREPAID,
        )
        PrepaidCardEntry.objects.create(
            user=self.user, card=self.prepaid, entry_type=PrepaidCardEntry.EntryType.OPENING,
            description="Abertura QA", amount=Decimal("100.00"),
            event_date=self.first_of_month, status=PrepaidCardEntry.Status.CONFIRMED,
        )
        self.credit = PaymentCard.objects.create(
            user=self.user, name="Crédito QA", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("2000.00"), closing_day=20, due_day=26,
            paying_account=self.account,
        )
        CardTransaction.objects.create(
            user=self.user, card=self.credit, category=self.expense_category,
            description="Compra existente", amount=Decimal("1800.00"),
            purchase_date=self.today, installment_number=1, installment_count=1,
            status=CardTransaction.Status.CONFIRMED,
        )

    def test_prepaid_purchase_above_balance_is_rejected(self):
        form = PrepaidCardEntryForm(
            {
                "card": str(self.prepaid.pk), "entry_type": "purchase",
                "event_date": self.today.isoformat(), "description": "Acima do saldo",
                "amount": "150.00", "category": str(self.expense_category.pk),
                "status": "confirmed",
            },
            user=self.user,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("amount", form.errors)

        ok = PrepaidCardEntryForm(
            {
                "card": str(self.prepaid.pk), "entry_type": "purchase",
                "event_date": self.today.isoformat(), "description": "Dentro do saldo",
                "amount": "90.00", "category": str(self.expense_category.pk),
                "status": "confirmed",
            },
            user=self.user,
        )
        self.assertTrue(ok.is_valid(), ok.errors)

    def test_credit_purchase_above_open_limit_is_rejected(self):
        base = {
            "card": str(self.credit.pk), "purchase_date": self.today.isoformat(),
            "description": "Nova compra", "category": str(self.expense_category.pk),
            "installment_count": "1", "status": "confirmed",
        }
        form = CardPurchaseForm({**base, "total_amount": "300.00"}, user=self.user)
        self.assertFalse(form.is_valid())
        self.assertIn("total_amount", form.errors)

        ok = CardPurchaseForm({**base, "total_amount": "150.00"}, user=self.user)
        self.assertTrue(ok.is_valid(), ok.errors)

    def test_prepaid_balance_helper_excludes_entry_being_edited(self):
        entry = PrepaidCardEntry.objects.create(
            user=self.user, card=self.prepaid, entry_type=PrepaidCardEntry.EntryType.PURCHASE,
            description="Compra QA", amount=Decimal("30.00"), event_date=self.today,
            status=PrepaidCardEntry.Status.CONFIRMED, category=self.expense_category,
        )
        self.assertEqual(prepaid_card_balance(self.prepaid, as_of=self.today), Decimal("70.00"))
        self.assertEqual(
            prepaid_card_balance(self.prepaid, as_of=self.today, exclude_pk=entry.pk),
            Decimal("100.00"),
        )


class AccountAuditAndEditingTests(QACorrecoesBase):
    """F05/F06: auditoria de conta e edição de cadastros inativos."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_account_create_edit_toggle_write_audit_and_history_page(self):
        response = self.client.post(reverse("account_create"), {
            "name": "Conta auditada", "account_type": "cash",
            "opening_balance": "10.00", "opening_date": "2026-06-01",
        })
        self.assertEqual(response.status_code, 302)
        account = FinancialAccount.objects.get(user=self.user, name="Conta auditada")

        self.client.post(reverse("account_edit", args=[account.pk]), {
            "name": "Conta auditada", "account_type": "cash",
            "opening_balance": "77.00", "opening_date": "2026-06-01",
        })
        self.client.post(reverse("account_toggle", args=[account.pk]))

        entries = list(account.audit_entries.order_by("created_at"))
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[1].before["opening_balance"], "10.00")
        self.assertEqual(entries[1].after["opening_balance"], "77.00")
        self.assertFalse(entries[2].after["is_active"])

        history = self.client.get(reverse("account_history", args=[account.pk]))
        self.assertEqual(history.status_code, 200)
        self.assertContains(history, "Histórico da conta")

        other = Client()
        other.force_login(get_user_model().objects.create_user(
            username="qa-outro", password="qa-other-password"))
        self.assertEqual(other.get(reverse("account_history", args=[account.pk])).status_code, 404)

    def test_inactive_category_and_account_can_be_edited(self):
        category = Category.objects.create(
            user=self.user, name="Inativa QA", kind=Category.Kind.EXPENSE, is_active=False,
        )
        response = self.client.get(reverse("category_edit", args=[category.pk]))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("category_edit", args=[category.pk]), {
            "name": "Inativa renomeada", "kind": "expense", "parent": "",
        })
        self.assertEqual(response.status_code, 302)
        category.refresh_from_db()
        self.assertEqual(category.name, "Inativa renomeada")

        inactive_account = FinancialAccount.objects.create(
            user=self.user, name="Conta inativa QA", account_type=FinancialAccount.AccountType.CASH,
            opening_balance=Decimal("5.00"), opening_date=date(2026, 6, 1), is_active=False,
        )
        self.assertEqual(
            self.client.get(reverse("account_edit", args=[inactive_account.pk])).status_code, 200
        )

    def test_self_delete_requires_correct_password(self):
        deletable = get_user_model().objects.create_user(
            username="qa-apagar", password="QaApagar#2026")
        client = Client()
        client.force_login(deletable)
        client.post(reverse("account_self_delete"), {"password": "senha-errada"})
        self.assertTrue(get_user_model().objects.filter(username="qa-apagar").exists())

        client.post(reverse("account_self_delete"), {"password": "QaApagar#2026"})
        self.assertFalse(get_user_model().objects.filter(username="qa-apagar").exists())


class PeriodAndNotFoundTests(QACorrecoesBase):
    """F08/F09: percentual com base negativa e período inválido avisado."""

    def test_delta_percent_with_nonpositive_base_is_none(self):
        self.assertIsNone(_delta_percent(Decimal("1978.10"), Decimal("-60.00")))
        self.assertIsNone(_delta_percent(Decimal("10.00"), Decimal("0.00")))
        self.assertEqual(_delta_percent(Decimal("110.00"), Decimal("100.00")), 10.0)

    def test_invalid_month_shows_warning_and_falls_back(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("dashboard"), {"mes": "13", "ano": "2026"})
        self.assertEqual(response.status_code, 200)
        messages = [str(message) for message in response.context["messages"]]
        self.assertTrue(any("Período inválido" in message for message in messages))

    def test_unknown_route_renders_branded_404(self):
        client = Client(raise_request_exception=False)
        response = client.get("/rota-inexistente-qa/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Esta página não existe", status_code=404)


class RegistrationAndImportWordingTests(QACorrecoesBase):
    """F10: erros de senha no campo certo e tipo da importação em português."""

    def test_weak_password_errors_land_on_password_field(self):
        form = RegistrationForm({
            "username": "qa-novo", "email": "qa-novo@example.com",
            "password1": "123456", "password2": "123456",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("password1", form.errors)
        self.assertIn("muito curta", str(form.errors["password1"]))

    def test_password_mismatch_stays_on_confirmation_field(self):
        form = RegistrationForm({
            "username": "qa-novo", "email": "qa-novo@example.com",
            "password1": "QaForte#2026", "password2": "OutraSenha#2026",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_import_preview_uses_portuguese_type_label(self):
        batch = CsvImportBatch.objects.create(
            user=self.user, account=self.account, file_name="qa.csv",
            headers=["Data", "Descrição", "Valor"],
            mapping={
                "date_column": "Data", "description_column": "Descrição",
                "amount_column": "Valor", "date_format": "auto",
                "amount_mode": "negative_expense",
            },
            rows=[{"Data": "10/06/2026", "Descrição": "Mercado QA", "Valor": "-25,90"}],
        )
        rows = _preview_csv_batch(batch)
        self.assertEqual(rows[0]["movement_type"], "expense")
        self.assertEqual(rows[0]["movement_type_label"], "Despesa")


class DuplicateGuardTests(QACorrecoesBase):
    """Duplicidades de orçamento/nomes viram erro de formulário, não HTTP 500."""

    def test_duplicate_monthly_budget_is_form_error_not_500(self):
        from dashboard.models import MonthlyBudget

        MonthlyBudget.objects.create(
            user=self.user, category=self.expense_category, year=2027, month=3, amount=Decimal("100.00"),
        )
        self.client.force_login(self.user)
        response = self.client.post(reverse("budget_create"), {
            "category": str(self.expense_category.pk), "month": 3, "year": 2027,
            "amount": "200.00", "note": "",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Já existe um plano para esta categoria neste mês")
        self.assertEqual(MonthlyBudget.objects.filter(user=self.user, month=3, year=2027).count(), 1)

    def test_duplicate_account_name_is_form_error_not_500(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("account_create"), {
            "name": "Conta QA", "account_type": "bank",
            "opening_balance": "0.00", "opening_date": "2026-06-01",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Já existe uma conta com este nome")


class BudgetCardLaunchTests(QACorrecoesBase):
    """'Lançar realizado' do orçamento: despesa de cartão marca a compra, sem duplicar."""

    def setUp(self):
        super().setUp()
        self.card = PaymentCard.objects.create(
            user=self.user, name="Cartão QA", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("2000.00"), closing_day=26, due_day=2, paying_account=self.account,
        )
        self.purchase = CardPurchase.objects.create(
            user=self.user, card=self.card, category=self.expense_category,
            description="Combustível QA", total_amount=Decimal("100.00"),
            purchase_date=date(2027, 1, 10), installment_count=1,
            status=CardPurchase.Status.PLANNED,
        )
        self.tx = CardTransaction.objects.create(
            user=self.user, purchase_plan=self.purchase, card=self.card,
            category=self.expense_category, description="Combustível QA",
            amount=Decimal("100.00"), purchase_date=date(2027, 1, 10),
            installment_number=1, installment_count=1, status=CardTransaction.Status.PLANNED,
        )
        MonthlyBudget.objects.create(
            user=self.user, category=self.expense_category, year=2027, month=1, amount=Decimal("300.00"),
        )
        self.client.force_login(self.user)

    def test_snapshot_flags_single_planned_card_purchase(self):
        snapshot = monthly_budget_snapshot(self.user, 2027, 1, as_of=date(2026, 12, 15))
        row = next(r for r in snapshot["rows"] if r["budget"].category_id == self.expense_category.pk)
        self.assertEqual(row["planned_card_purchase_id"], self.purchase.pk)
        self.assertEqual(row["planned_card_count"], 1)

    def test_post_marks_purchase_and_installments_realized_without_bank_movement(self):
        movements_before = FinancialMovement.objects.filter(user=self.user).count()
        response = self.client.post(reverse("budget_launch_card_purchase", args=[self.purchase.pk]))
        self.assertEqual(response.status_code, 302)
        self.purchase.refresh_from_db()
        self.tx.refresh_from_db()
        self.assertEqual(self.purchase.status, CardPurchase.Status.CONFIRMED)
        self.assertEqual(self.tx.status, CardTransaction.Status.CONFIRMED)
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), movements_before)
        self.assertGreaterEqual(self.purchase.audit_entries.count(), 1)

        # Repetir não encontra mais a compra como prevista.
        response = self.client.post(reverse("budget_launch_card_purchase", args=[self.purchase.pk]))
        self.assertEqual(response.status_code, 404)

    def test_only_post_and_owner(self):
        response = self.client.get(reverse("budget_launch_card_purchase", args=[self.purchase.pk]))
        self.assertEqual(response.status_code, 405)
        other = Client()
        other.force_login(get_user_model().objects.create_user(
            username="qa-outro2", password="qa-other-password"))
        response = other.post(reverse("budget_launch_card_purchase", args=[self.purchase.pk]))
        self.assertEqual(response.status_code, 404)

    def test_snapshot_destination_is_account_from_planned_movement(self):
        other_category = Category.objects.create(
            user=self.user, name="Luz QA", kind=Category.Kind.EXPENSE
        )
        MonthlyBudget.objects.create(
            user=self.user, category=other_category, year=2027, month=1, amount=Decimal("150.00"),
        )
        FinancialMovement.objects.create(
            user=self.user, description="Conta de luz", amount=Decimal("150.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.PLANNED,
            competence_date=date(2027, 1, 10), due_date=date(2027, 1, 10),
            account=self.account, category=other_category,
        )
        snapshot = monthly_budget_snapshot(self.user, 2027, 1, as_of=date(2026, 12, 15))
        row = next(r for r in snapshot["rows"] if r["budget"].category_id == other_category.pk)
        self.assertEqual(row["launch_destination"]["type"], "account")
        self.assertEqual(row["launch_destination"]["account_id"], self.account.pk)

    def test_account_launch_from_budget_creates_confirmed_movement(self):
        other_category = Category.objects.create(
            user=self.user, name="Luz QA 2", kind=Category.Kind.EXPENSE
        )
        response = self.client.post(reverse("budget_launch_account_movement"), {
            "category": str(other_category.pk), "account": str(self.account.pk),
            "amount": "123.45", "competence_date": "2027-01-15",
            "budget_month": "1", "budget_year": "2027", "description": "Conta de luz",
        })
        self.assertEqual(response.status_code, 302)
        movement = FinancialMovement.objects.get(user=self.user, description="Conta de luz")
        self.assertEqual(movement.status, FinancialMovement.Status.CONFIRMED)
        self.assertEqual(movement.settlement_date, date(2027, 1, 15))
        self.assertEqual(movement.audit_entries.count(), 1)

        # Data fora do mês do orçamento é recusada sem criar lançamento.
        response = self.client.post(reverse("budget_launch_account_movement"), {
            "category": str(other_category.pk), "account": str(self.account.pk),
            "amount": "10.00", "competence_date": "2027-02-15",
            "budget_month": "1", "budget_year": "2027", "description": "Data errada",
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(FinancialMovement.objects.filter(user=self.user, description="Data errada").exists())

    def test_single_card_transaction_launch(self):
        tx = CardTransaction.objects.create(
            user=self.user, card=self.card, category=self.expense_category,
            description="Compra avulsa QA", amount=Decimal("50.00"),
            purchase_date=date(2027, 1, 12), installment_number=1, installment_count=1,
            status=CardTransaction.Status.PLANNED,
        )
        response = self.client.post(reverse("budget_launch_card_transaction", args=[tx.pk]))
        self.assertEqual(response.status_code, 302)
        tx.refresh_from_db()
        self.assertEqual(tx.status, CardTransaction.Status.CONFIRMED)
        self.assertEqual(tx.audit_entries.count(), 1)

    def test_unified_account_destination_creates_bank_movement(self):
        response = self.client.post(reverse("budget_launch_realized"), {
            "category": str(self.expense_category.pk), "budget_month": "1", "budget_year": "2027",
            "amount": "80.00", "competence_date": "2027-01-15", "description": "Gasto na conta",
            "destination": f"account:{self.account.pk}",
            "purchase_id": str(self.purchase.pk), "transaction_id": "",
        })
        self.assertEqual(response.status_code, 302)
        movement = FinancialMovement.objects.get(user=self.user, description="Gasto na conta")
        self.assertEqual(movement.status, FinancialMovement.Status.CONFIRMED)
        self.assertEqual(movement.account_id, self.account.pk)
        # A compra prevista no cartao continua prevista (destino trocado para a conta).
        self.purchase.refresh_from_db()
        self.assertEqual(self.purchase.status, CardPurchase.Status.PLANNED)

    def test_unified_card_destination_flips_purchase_applying_edits(self):
        response = self.client.post(reverse("budget_launch_realized"), {
            "category": str(self.expense_category.pk), "budget_month": "1", "budget_year": "2027",
            "amount": "120.00", "competence_date": "2027-01-12", "description": "Combustível QA editado",
            "destination": f"card:{self.card.pk}",
            "purchase_id": str(self.purchase.pk), "transaction_id": "",
        })
        self.assertEqual(response.status_code, 302)
        self.purchase.refresh_from_db()
        self.tx.refresh_from_db()
        self.assertEqual(self.purchase.status, CardPurchase.Status.CONFIRMED)
        self.assertEqual(self.purchase.total_amount, Decimal("120.00"))
        self.assertEqual(self.purchase.description, "Combustível QA editado")
        self.assertEqual(self.tx.amount, Decimal("120.00"))
        self.assertEqual(self.tx.purchase_date, date(2027, 1, 12))
        self.assertEqual(
            FinancialMovement.objects.filter(user=self.user, description="Combustível QA editado").count(), 0,
        )

    def test_unified_card_without_planned_creates_realized_purchase(self):
        new_category = Category.objects.create(
            user=self.user, name="Farmácia QA", kind=Category.Kind.EXPENSE
        )
        today = timezone.localdate()
        response = self.client.post(reverse("budget_launch_realized"), {
            "category": str(new_category.pk),
            "budget_month": str(today.month), "budget_year": str(today.year),
            "amount": "150.00", "competence_date": today.isoformat(), "description": "Farmácia QA",
            "destination": f"card:{self.card.pk}", "purchase_id": "", "transaction_id": "",
        })
        self.assertEqual(response.status_code, 302)
        purchase = CardPurchase.objects.get(user=self.user, category=new_category)
        self.assertEqual(purchase.status, CardPurchase.Status.CONFIRMED)
        self.assertEqual(purchase.installments.get().status, CardTransaction.Status.CONFIRMED)

    def test_unified_rejects_date_outside_budget_month(self):
        response = self.client.post(reverse("budget_launch_realized"), {
            "category": str(self.expense_category.pk), "budget_month": "1", "budget_year": "2027",
            "amount": "10.00", "competence_date": "2027-02-15", "description": "Fora do mês",
            "destination": f"account:{self.account.pk}", "purchase_id": "", "transaction_id": "",
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(FinancialMovement.objects.filter(user=self.user, description="Fora do mês").exists())

    def test_revert_card_purchase_returns_to_planned(self):
        self.purchase.status = CardPurchase.Status.CONFIRMED
        self.purchase.save()
        self.tx.status = CardTransaction.Status.CONFIRMED
        self.tx.save()
        response = self.client.post(reverse("budget_revert_card_purchase", args=[self.purchase.pk]))
        self.assertEqual(response.status_code, 302)
        self.purchase.refresh_from_db()
        self.tx.refresh_from_db()
        self.assertEqual(self.purchase.status, CardPurchase.Status.PLANNED)
        self.assertEqual(self.tx.status, CardTransaction.Status.PLANNED)

    def test_revert_account_movement_returns_to_planned_without_settlement(self):
        movement = FinancialMovement.objects.create(
            user=self.user, description="Luz QA", amount=Decimal("150.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2027, 1, 15), settlement_date=date(2027, 1, 15),
            account=self.account, category=self.expense_category,
            external_source="budget_launch",
            external_reference=f"{self.expense_category.pk}:2027-1:{self.account.pk}",
        )
        response = self.client.post(reverse("budget_revert_account_movement", args=[movement.pk]))
        self.assertEqual(response.status_code, 302)
        movement.refresh_from_db()
        self.assertEqual(movement.status, FinancialMovement.Status.PLANNED)
        self.assertIsNone(movement.settlement_date)

    def test_unified_switching_card_moves_purchase_without_duplicating(self):
        other_card = PaymentCard.objects.create(
            user=self.user, name="Outro Cartão QA", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("900.00"), closing_day=26, due_day=2, paying_account=self.account,
        )
        purchases_before = CardPurchase.objects.filter(user=self.user).count()
        response = self.client.post(reverse("budget_launch_realized"), {
            "category": str(self.expense_category.pk), "budget_month": "1", "budget_year": "2027",
            "amount": "100.00", "competence_date": "2027-01-10", "description": "Combustível QA",
            "destination": f"card:{other_card.pk}",
            "purchase_id": str(self.purchase.pk), "transaction_id": "",
        })
        self.assertEqual(response.status_code, 302)
        self.purchase.refresh_from_db()
        self.assertEqual(self.purchase.card_id, other_card.pk)
        self.assertEqual(self.purchase.status, CardPurchase.Status.CONFIRMED)
        self.assertEqual(CardPurchase.objects.filter(user=self.user).count(), purchases_before)

    def test_snapshot_flags_realized_card_purchase(self):
        self.purchase.status = CardPurchase.Status.CONFIRMED
        self.purchase.save()
        self.tx.status = CardTransaction.Status.CONFIRMED
        self.tx.save()
        snapshot = monthly_budget_snapshot(self.user, 2027, 1, as_of=date(2026, 12, 15))
        row = next(r for r in snapshot["rows"] if r["budget"].category_id == self.expense_category.pk)
        self.assertEqual(row["realized_card_purchase_id"], self.purchase.pk)
        self.assertIn("Combustível QA", row["realized_card_summary"])


class MovementCreateShortcutTests(QACorrecoesBase):
    """Regressão: abrir 'Nova movimentação' sem o atalho ?categoria= dava 500
    (UUID vazio/inválido na consulta da categoria)."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_get_without_params_renders_form(self):
        response = self.client.get(reverse("movement_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Novo registro")

    def test_get_with_empty_categoria_renders_form(self):
        response = self.client.get(reverse("movement_create"), {"categoria": ""})
        self.assertEqual(response.status_code, 200)

    def test_get_with_invalid_categoria_renders_form(self):
        response = self.client.get(reverse("movement_create"), {"categoria": "nao-e-uuid"})
        self.assertEqual(response.status_code, 200)

    def test_get_with_valid_categoria_prefills_shortcut(self):
        response = self.client.get(reverse("movement_create"), {
            "categoria": str(self.expense_category.pk),
            "valor": "123.45", "mes": "1", "ano": "2027",
        })
        self.assertEqual(response.status_code, 200)
        initial = response.context["form"].initial
        self.assertEqual(initial["category"], self.expense_category.pk)
        self.assertEqual(initial["amount"], Decimal("123.45"))
        self.assertEqual(initial["competence_date"], date(2027, 1, 1))


class PreviousBalanceTests(QACorrecoesBase):
    """Saldo anterior: saldo real nas contas no fim do mês anterior ao exibido
    (sobra transportada), no Painel (total e por conta) e nas Movimentações."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        # Conta QA da base: abertura de R$ 500,00 em 01/01/2026.
        FinancialMovement.objects.create(
            user=self.user, description="Receita jan", amount=Decimal("200.00"),
            movement_type=FinancialMovement.MovementType.INCOME,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 1, 10), settlement_date=date(2026, 1, 10),
            account=self.account, category=self.income_category,
        )
        FinancialMovement.objects.create(
            user=self.user, description="Despesa fev", amount=Decimal("50.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 2, 5), settlement_date=date(2026, 2, 5),
            account=self.account, category=self.expense_category,
        )

    def test_dashboard_previous_balance_consolidated_and_per_account(self):
        snapshot = dashboard_snapshot(self.user, 2026, 3, as_of=date(2026, 12, 15))
        self.assertEqual(snapshot["previous_as_of"], date(2026, 2, 28))
        self.assertEqual(snapshot["previous_balance"], Decimal("650.00"))
        row = next(r for r in snapshot["account_rows"] if r["account"].pk == self.account.pk)
        self.assertEqual(row["previous_balance"], Decimal("650.00"))
        projection_row = next(r for r in snapshot["projection_rows"] if r["account"].pk == self.account.pk)
        self.assertEqual(projection_row["previous_balance"], Decimal("650.00"))

    def test_dashboard_previous_balance_excludes_current_month(self):
        snapshot = dashboard_snapshot(self.user, 2026, 2, as_of=date(2026, 12, 15))
        self.assertEqual(snapshot["previous_as_of"], date(2026, 1, 31))
        self.assertEqual(snapshot["previous_balance"], Decimal("700.00"))

    def test_dashboard_previous_balance_excludes_opening_on_period_start(self):
        # Conta QA abre em 01/01/2026 com R$ 500: ao ver janeiro/2026, o saldo
        # anterior é estrito (fim de dez/2025) — a abertura do dia 1º não entra.
        snapshot = dashboard_snapshot(self.user, 2026, 1, as_of=date(2026, 12, 15))
        self.assertEqual(snapshot["previous_as_of"], date(2025, 12, 31))
        self.assertEqual(snapshot["previous_balance"], Decimal("0.00"))

    def test_budget_snapshot_previous_and_planned_balance(self):
        MonthlyBudget.objects.create(
            user=self.user, category=self.income_category, year=2026, month=2, amount=Decimal("300.00")
        )
        MonthlyBudget.objects.create(
            user=self.user, category=self.expense_category, year=2026, month=2, amount=Decimal("120.00")
        )
        snapshot = monthly_budget_snapshot(self.user, 2026, 2, as_of=date(2026, 12, 15))
        self.assertEqual(snapshot["previous_as_of"], date(2026, 1, 31))
        self.assertEqual(snapshot["previous_balance"], Decimal("700.00"))
        self.assertEqual(snapshot["planned_balance"], Decimal("880.00"))

    def test_movement_list_previous_balance_before_period(self):
        response = self.client.get(f"{reverse('movement_list')}?de=2026-03-01&ate=2026-03-31")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["previous_as_of"], date(2026, 2, 28))
        self.assertEqual(response.context["previous_balance"], Decimal("650.00"))
        self.assertContains(response, "Saldo anterior")

    def test_movement_list_previous_balance_scoped_to_account(self):
        other = FinancialAccount.objects.create(
            user=self.user, name="Outra Conta QA", account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("80.00"), opening_date=date(2026, 1, 1),
        )
        response = self.client.get(
            f"{reverse('movement_list')}?de=2026-03-01&ate=2026-03-31&conta={other.pk}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["previous_balance"], Decimal("80.00"))


class CardTransactionTotalsTests(QACorrecoesBase):
    """Compras do cartão: totais do período exibido (canceladas fora da soma)."""

    def setUp(self):
        super().setUp()
        self.card = PaymentCard.objects.create(
            user=self.user, name="Cartão QA", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("2000.00"), closing_day=26, due_day=2, paying_account=self.account,
        )

        def tx(description, amount, when, status):
            return CardTransaction.objects.create(
                user=self.user, card=self.card, category=self.expense_category,
                description=description, amount=Decimal(amount), purchase_date=when,
                installment_number=1, installment_count=1, status=status,
            )

        tx("Confirmada", "100.00", date(2026, 6, 8), CardTransaction.Status.CONFIRMED)
        tx("Prevista", "50.00", date(2026, 6, 9), CardTransaction.Status.PLANNED)
        tx("Cancelada", "999.00", date(2026, 6, 10), CardTransaction.Status.CANCELLED)
        tx("Julho", "70.00", date(2026, 7, 1), CardTransaction.Status.CONFIRMED)
        self.client.force_login(self.user)

    def test_totals_exclude_cancelled_and_other_months(self):
        # Fechamento dia 26/vencimento dia 2: compras de junho vencem em julho.
        response = self.client.get(reverse("card_transaction_list"), {"mes": 7, "ano": 2026})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_amount"], Decimal("150.00"))
        self.assertEqual(response.context["confirmed_amount"], Decimal("100.00"))
        self.assertEqual(response.context["planned_amount"], Decimal("50.00"))
        self.assertEqual(response.context["total_count"], 2)
        self.assertContains(response, "Total em compras")

    def test_purchase_after_closing_belongs_to_next_invoice_month(self):
        # 27/06 é depois do fechamento de 26/06: só aparece no vencimento de agosto.
        CardTransaction.objects.create(
            user=self.user, card=self.card, category=self.expense_category,
            description="Pós-fechamento", amount=Decimal("45.00"),
            purchase_date=date(2026, 6, 27), installment_number=1, installment_count=1,
            status=CardTransaction.Status.CONFIRMED,
        )
        july = self.client.get(reverse("card_transaction_list"), {"mes": 7, "ano": 2026})
        self.assertEqual(july.context["total_amount"], Decimal("150.00"))

        august = self.client.get(reverse("card_transaction_list"), {"mes": 8, "ano": 2026})
        self.assertEqual(august.context["total_amount"], Decimal("115.00"))
        self.assertEqual(august.context["confirmed_amount"], Decimal("115.00"))
        self.assertEqual(august.context["total_count"], 2)


class CardTransactionGroupsTests(QACorrecoesBase):
    """Compras do cartão separadas por cartão: grupos e totais por cartão."""

    def setUp(self):
        super().setUp()
        self.card_a = PaymentCard.objects.create(
            user=self.user, name="Alpha Card", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("2000.00"), closing_day=26, due_day=2, paying_account=self.account,
        )
        self.card_b = PaymentCard.objects.create(
            user=self.user, name="Beta Card", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("2000.00"), closing_day=26, due_day=2, paying_account=self.account,
        )

        def tx(card, description, amount, when, status):
            return CardTransaction.objects.create(
                user=self.user, card=card, category=self.expense_category,
                description=description, amount=Decimal(amount), purchase_date=when,
                installment_number=1, installment_count=1, status=status,
            )

        tx(self.card_a, "Alpha confirmada", "100.00", date(2026, 6, 8), CardTransaction.Status.CONFIRMED)
        tx(self.card_a, "Alpha prevista", "50.00", date(2026, 6, 9), CardTransaction.Status.PLANNED)
        tx(self.card_b, "Beta confirmada", "200.00", date(2026, 6, 8), CardTransaction.Status.CONFIRMED)
        tx(self.card_b, "Beta cancelada", "999.00", date(2026, 6, 10), CardTransaction.Status.CANCELLED)
        self.client.force_login(self.user)

    def test_groups_separated_by_card_with_per_card_totals(self):
        # Fechamento dia 26/vencimento dia 2: compras de junho vencem em julho.
        response = self.client.get(reverse("card_transaction_list"), {"mes": 7, "ano": 2026})
        self.assertEqual(response.status_code, 200)
        groups = response.context["card_groups"]
        self.assertEqual([g["card"].name for g in groups], ["Alpha Card", "Beta Card"])
        alpha, beta = groups
        self.assertEqual(alpha["total_amount"], Decimal("150.00"))
        self.assertEqual(alpha["confirmed_amount"], Decimal("100.00"))
        self.assertEqual(alpha["planned_amount"], Decimal("50.00"))
        self.assertEqual(alpha["total_count"], 2)
        self.assertEqual(beta["total_amount"], Decimal("200.00"))
        self.assertEqual(beta["total_count"], 1)
        # O total geral continua o mesmo (sem canceladas).
        self.assertEqual(response.context["total_amount"], Decimal("350.00"))
        html = response.content.decode()
        self.assertLess(html.index("Alpha Card"), html.index("Beta Card"))
        # Trio de cards duplicado: 1 geral (topo) + 1 por cartão.
        self.assertEqual(html.count("Total em compras"), 1 + len(groups))


class CardEditRealizarTests(QACorrecoesBase):
    """Editar compra prevista (mês futuro) para Realizada precisa valer —
    a regra 'futuro = previsão' só vale na criação, nunca na edição."""

    def setUp(self):
        super().setUp()
        self.card = PaymentCard.objects.create(
            user=self.user, name="Cartão QA", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("5000.00"), closing_day=26, due_day=2, paying_account=self.account,
        )
        self.client.force_login(self.user)

    def test_edit_future_planned_purchase_to_confirmed_sticks(self):
        purchase = CardPurchase.objects.create(
            user=self.user, card=self.card, category=self.expense_category,
            description="Futura QA", total_amount=Decimal("300.00"),
            purchase_date=date(2027, 1, 10), installment_count=3,
            status=CardPurchase.Status.PLANNED,
        )
        first = CardTransaction.objects.create(
            user=self.user, purchase_plan=purchase, card=self.card, category=self.expense_category,
            description="Futura QA", amount=Decimal("100.00"), purchase_date=date(2027, 1, 10),
            installment_number=1, installment_count=3, status=CardTransaction.Status.PLANNED,
        )
        response = self.client.post(reverse("card_transaction_edit", args=[first.pk]), {
            "card": str(self.card.pk), "purchase_date": "2027-01-10", "description": "Futura QA",
            "category": str(self.expense_category.pk), "total_amount": "300.00",
            "installment_count": "3", "status": "confirmed",
        })
        self.assertEqual(response.status_code, 302)
        purchase.refresh_from_db()
        self.assertEqual(purchase.status, CardPurchase.Status.CONFIRMED)
        statuses = list(
            purchase.installments.exclude(status=CardTransaction.Status.CANCELLED)
            .values_list("status", flat=True)
        )
        self.assertEqual(statuses, [CardTransaction.Status.CONFIRMED] * 3)

    def test_edit_future_standalone_transaction_to_confirmed_sticks(self):
        tx = CardTransaction.objects.create(
            user=self.user, card=self.card, category=self.expense_category,
            description="Avulsa QA", amount=Decimal("80.00"), purchase_date=date(2027, 1, 15),
            installment_number=1, installment_count=1, status=CardTransaction.Status.PLANNED,
        )
        response = self.client.post(reverse("card_transaction_edit", args=[tx.pk]), {
            "card": str(self.card.pk), "purchase_date": "2027-01-15", "description": "Avulsa QA",
            "category": str(self.expense_category.pk), "amount": "80.00", "status": "confirmed",
        })
        self.assertEqual(response.status_code, 302)
        tx.refresh_from_db()
        self.assertEqual(tx.status, CardTransaction.Status.CONFIRMED)

    def test_create_future_purchase_still_defaults_to_planned(self):
        form = CardPurchaseForm(
            {
                "card": str(self.card.pk), "purchase_date": "2027-02-10",
                "description": "Nova futura", "category": str(self.expense_category.pk),
                "total_amount": "120.00", "installment_count": "1", "status": "confirmed",
            },
            user=self.user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["status"], CardPurchase.Status.PLANNED)


class CardInvoiceTotalsTests(QACorrecoesBase):
    """Faturas do cartão: quinteto de totais duplicado por cartão."""

    def setUp(self):
        super().setUp()
        self.card_a = PaymentCard.objects.create(
            user=self.user, name="Alpha Card", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("5000.00"), closing_day=26, due_day=2, paying_account=self.account,
        )
        self.card_b = PaymentCard.objects.create(
            user=self.user, name="Beta Card", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("5000.00"), closing_day=26, due_day=2, paying_account=self.account,
        )

        def tx(card, description, amount, when, status):
            return CardTransaction.objects.create(
                user=self.user, card=card, category=self.expense_category,
                description=description, amount=Decimal(amount), purchase_date=when,
                installment_number=1, installment_count=1, status=status,
            )

        # Ciclo que fecha em 26/12/2026 e vence em 02/01/2027.
        tx(self.card_a, "Alpha realizada", "100.00", date(2026, 12, 10), CardTransaction.Status.CONFIRMED)
        tx(self.card_a, "Alpha prevista", "50.00", date(2026, 12, 11), CardTransaction.Status.PLANNED)
        tx(self.card_b, "Beta realizada", "200.00", date(2026, 12, 10), CardTransaction.Status.CONFIRMED)
        self.client.force_login(self.user)

    def test_per_card_totals_split_by_card(self):
        response = self.client.get(reverse("card_invoice_list"), {"mes": 1, "ano": 2027})
        self.assertEqual(response.status_code, 200)
        groups = response.context["card_groups"]
        self.assertEqual([g["card"].name for g in groups], ["Alpha Card", "Beta Card"])
        alpha, beta = groups
        self.assertEqual(alpha["realized"], Decimal("100.00"))
        self.assertEqual(alpha["forecast"], Decimal("50.00"))
        self.assertEqual(alpha["projected_total"], Decimal("150.00"))
        self.assertEqual(beta["realized"], Decimal("200.00"))
        self.assertEqual(beta["projected_total"], Decimal("200.00"))
        self.assertEqual(response.context["realized_total"], Decimal("300.00"))
        # Quinteto duplicado: 1 geral (topo) + 1 por cartão.
        self.assertEqual(response.content.decode().count("Compras realizadas"), 1 + len(groups))
