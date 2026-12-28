from datetime import date
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from dashboard.models import (
    Category,
    FinancialAccount,
    FinancialMovement,
    RecurringMovement,
    RecurringMovementAudit,
)
from dashboard.recurring_services import generate_for_month, generate_next, next_competence, stop_recurring
from dashboard.services import dashboard_snapshot, upcoming_obligations


class RecurringGenerationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="rec-owner", password="qa-test-password")
        self.other = User.objects.create_user(username="rec-other", password="qa-test-password")
        self.checking = FinancialAccount.objects.create(
            user=self.user,
            name="Conta recorrência QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.savings = FinancialAccount.objects.create(
            user=self.user,
            name="Reserva recorrência QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.other_account = FinancialAccount.objects.create(
            user=self.other,
            name="Conta outro recorrência",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.rent_category = Category.objects.create(
            user=self.user, name="Aluguel QA", kind=Category.Kind.EXPENSE
        )
        self.salary_category = Category.objects.create(
            user=self.user, name="Salário recorrência QA", kind=Category.Kind.INCOME
        )

    def _recurring(self, **overrides):
        data = {
            "user": self.user,
            "description": "Aluguel QA",
            "movement_type": FinancialMovement.MovementType.EXPENSE,
            "amount": Decimal("900.00"),
            "account": self.checking,
            "category": self.rent_category,
            "day_of_month": 10,
            "start_date": date(2026, 1, 1),
        }
        data.update(overrides)
        return RecurringMovement.objects.create(**data)

    def test_february_clamps_day_31_to_month_end(self):
        rule = self._recurring(day_of_month=31, start_date=date(2026, 1, 31))

        result = generate_for_month(self.user, 2026, 2)

        self.assertEqual(len(result["created"]), 1)
        movement = result["created"][0]
        self.assertEqual(movement.competence_date, date(2026, 2, 28))
        self.assertEqual(movement.due_date, date(2026, 2, 28))
        self.assertEqual(movement.status, FinancialMovement.Status.PLANNED)
        self.assertEqual(movement.recurring_movement, rule)
        self.assertEqual(movement.audit_entries.count(), 1)

    def test_generation_is_idempotent_and_respects_start_and_end(self):
        self._recurring(start_date=date(2026, 3, 15), day_of_month=10)
        ended = self._recurring(description="Encerrada QA", end_date=date(2026, 1, 31), day_of_month=5)

        march = generate_for_month(self.user, 2026, 3)
        # Mar/10 é anterior ao início (15/03); a encerrada terminou em 31/01.
        self.assertEqual(len(march["created"]), 0)

        april = generate_for_month(self.user, 2026, 4)
        self.assertEqual(len(april["created"]), 1)

        again = generate_for_month(self.user, 2026, 4)
        self.assertEqual(len(again["created"]), 0)
        self.assertTrue(any(item["reason"] == "competência já gerada" for item in again["skipped"]))
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 1)
        self.assertEqual(ended.generated_movements.count(), 0)

    def test_dry_run_and_inactive_do_not_create(self):
        rule = self._recurring()

        preview = generate_for_month(self.user, 2026, 12, dry_run=True)
        self.assertEqual(len(preview["created"]), 1)
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 0)

        rule.is_active = False
        rule.save(update_fields=["is_active"])
        paused = generate_for_month(self.user, 2026, 12)
        self.assertEqual(len(paused["created"]), 0)
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 0)

    def test_next_competence_and_generate_next(self):
        rule = self._recurring(start_date=date(2026, 11, 1))
        generate_for_month(self.user, 2026, 11)

        self.assertEqual(next_competence(rule, date(2026, 12, 14)), date(2026, 12, 10))

        result = generate_next(rule, date(2026, 12, 14))
        self.assertEqual(len(result["created"]), 1)
        self.assertEqual(result["created"][0].competence_date, date(2026, 12, 10))
        self.assertEqual(next_competence(rule, date(2026, 12, 14)), date(2027, 1, 10))

    def test_stop_recurring_preserves_generated_movements(self):
        rule = self._recurring()
        generate_for_month(self.user, 2026, 11)

        stop_recurring(rule, date(2026, 12, 14))

        rule.refresh_from_db()
        self.assertFalse(rule.is_active)
        self.assertEqual(rule.end_date, date(2026, 11, 30))
        self.assertEqual(rule.generated_movements.count(), 1)

        january = generate_for_month(self.user, 2027, 1)
        self.assertEqual(len(january["created"]), 0)

    def test_management_command_dry_run_then_real(self):
        self._recurring()

        out = StringIO()
        call_command("generate_recurring_movements", "--month", "2026-12", "--dry-run", stdout=out)
        self.assertIn("simulação", out.getvalue())
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 0)

        out = StringIO()
        call_command("generate_recurring_movements", "--month", "2026-12", stdout=out)
        self.assertIn("1 movimentações", out.getvalue())
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 1)

        out = StringIO()
        call_command("generate_recurring_movements", "--month", "2026-12", stdout=out)
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 1)


    def test_ungenerated_recurring_counts_in_projection_and_pending(self):
        # IPVA: 5 parcelas mensais de jan a mai/2027, ainda não geradas.
        self._recurring(
            description="IPVA QA",
            movement_type=FinancialMovement.MovementType.INCOME,
            amount=Decimal("183.23"),
            category=self.salary_category,
            day_of_month=20,
            start_date=date(2027, 1, 20),
            end_date=date(2027, 5, 26),
        )
        as_of = date(2026, 12, 28)

        may = dashboard_snapshot(self.user, 2027, 5, as_of=as_of)
        ipva_events = [e for e in may["projection_events"] if e["description"] == "IPVA QA"]
        self.assertEqual(
            [e["date"] for e in ipva_events],
            [date(2027, 1, 20), date(2027, 2, 20), date(2027, 3, 20), date(2027, 4, 20), date(2027, 5, 20)],
        )
        # Saldo inicial 500 + 5 x 183,23, sem nada ter sido gerado no banco.
        self.assertEqual(may["projected_consolidated_balance"], Decimal("1416.15"))
        self.assertEqual(FinancialMovement.objects.filter(user=self.user).count(), 0)

        pending_before = upcoming_obligations(self.user, as_of, days=30)
        self.assertEqual(
            len([e for e in pending_before["entries"] if e["title"] == "IPVA QA"]), 1
        )

        # Depois de gerar janeiro, a competência gerada não conta em dobro.
        generate_for_month(self.user, 2027, 1)
        may_after = dashboard_snapshot(self.user, 2027, 5, as_of=as_of)
        self.assertEqual(
            len([e for e in may_after["projection_events"] if e["description"] == "IPVA QA"]), 5
        )
        self.assertEqual(may_after["projected_consolidated_balance"], Decimal("1416.15"))
        pending_after = upcoming_obligations(self.user, as_of, days=30)
        self.assertEqual(
            len([e for e in pending_after["entries"] if e["title"] == "IPVA QA"]), 1
        )


class RecurringViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="rec-view-owner", password="qa-test-password")
        self.other = User.objects.create_user(username="rec-view-other", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta view recorrência",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.other_account = FinancialAccount.objects.create(
            user=self.other,
            name="Conta view outro recorrência",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.category = Category.objects.create(
            user=self.user, name="Assinatura view", kind=Category.Kind.EXPENSE
        )
        self.client.force_login(self.user)

    def _payload(self, **overrides):
        data = {
            "description": "Assinatura QA",
            "movement_type": FinancialMovement.MovementType.EXPENSE,
            "amount": "49.90",
            "account": str(self.account.pk),
            "destination_account": "",
            "category": str(self.category.pk),
            "day_of_month": "5",
            "start_date": "2026-12-01",
            "end_date": "",
            "note": "",
        }
        data.update(overrides)
        return data

    def test_create_edit_pause_and_stop_are_audited(self):
        response = self.client.post(reverse("recurring_create"), self._payload())
        self.assertEqual(response.status_code, 302)
        rule = RecurringMovement.objects.get(user=self.user)
        self.assertEqual(
            RecurringMovementAudit.objects.get(recurring=rule).action,
            RecurringMovementAudit.Action.CREATED,
        )

        # Gera dezembro e edita a regra: o movimento gerado não muda.
        generate_for_month(self.user, 2026, 12)
        response = self.client.post(
            reverse("recurring_edit", args=[rule.pk]),
            self._payload(description="Assinatura nova QA", amount="59.90"),
        )
        self.assertEqual(response.status_code, 302)
        generated = FinancialMovement.objects.get(user=self.user)
        self.assertEqual(generated.description, "Assinatura QA")
        self.assertEqual(generated.amount, Decimal("49.90"))
        january = generate_for_month(self.user, 2027, 1)
        self.assertEqual(january["created"][0].description, "Assinatura nova QA")
        self.assertEqual(
            RecurringMovementAudit.objects.filter(
                recurring=rule, action=RecurringMovementAudit.Action.UPDATED
            ).count(),
            1,
        )

        self.client.post(reverse("recurring_toggle", args=[rule.pk]))
        rule.refresh_from_db()
        self.assertFalse(rule.is_active)

        self.client.post(reverse("recurring_stop", args=[rule.pk]))
        rule.refresh_from_db()
        self.assertFalse(rule.is_active)
        self.assertEqual(
            RecurringMovementAudit.objects.filter(
                recurring=rule, action=RecurringMovementAudit.Action.CANCELLED
            ).count(),
            1,
        )

    def test_transfer_without_destination_is_rejected(self):
        response = self.client.post(
            reverse("recurring_create"),
            self._payload(movement_type=FinancialMovement.MovementType.TRANSFER, category=""),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(RecurringMovement.objects.filter(user=self.user).exists())

    def test_list_generate_month_and_isolation(self):
        rule = RecurringMovement.objects.create(
            user=self.user,
            description="Internet QA",
            movement_type=FinancialMovement.MovementType.EXPENSE,
            amount=Decimal("120.00"),
            account=self.account,
            category=self.category,
            day_of_month=15,
            start_date=date(2026, 12, 1),
        )
        other_rule = RecurringMovement.objects.create(
            user=self.other,
            description="Segredo recorrência QA",
            movement_type=FinancialMovement.MovementType.EXPENSE,
            amount=Decimal("999.00"),
            account=self.other_account,
            day_of_month=15,
            start_date=date(2026, 12, 1),
        )

        listing = self.client.get(reverse("recurring_list"))
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "Internet QA")
        self.assertNotContains(listing, "Segredo recorrência QA")

        response = self.client.post(reverse("recurring_generate_month"), {"mes": 12, "ano": 2026})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(rule.generated_movements.count(), 1)
        self.assertEqual(other_rule.generated_movements.count(), 0)

        self.client.post(reverse("recurring_generate_next", args=[rule.pk]))
        # Dezembro já existia; a próxima foi gerada para janeiro.
        self.assertEqual(rule.generated_movements.count(), 2)
        self.assertIn(
            date(2026, 12, 15),
            set(rule.generated_movements.values_list("competence_date", flat=True)),
        )

        self.client.force_login(self.other)
        forbidden = self.client.get(reverse("recurring_edit", args=[rule.pk]))
        self.assertEqual(forbidden.status_code, 404)

    def test_anonymous_is_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("recurring_list"))
        self.assertEqual(response.status_code, 302)
