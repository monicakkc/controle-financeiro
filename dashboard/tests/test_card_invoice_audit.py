from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dashboard.models import (
    CardInvoice,
    CardInvoiceAudit,
    CardInvoicePayment,
    CardInvoicePaymentAudit,
    CardTransaction,
    Category,
    FinancialAccount,
    PaymentCard,
)


class CardInvoiceAuditTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="invoice-owner", password="qa-test-password")
        self.other_user = User.objects.create_user(username="invoice-other", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta fatura QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("1000.00"),
            opening_date=timezone.localdate().replace(day=1) - timedelta(days=60),
        )
        self.category = Category.objects.create(
            user=self.user, name="Assinaturas QA", kind=Category.Kind.EXPENSE
        )
        self.card = PaymentCard.objects.create(
            user=self.user,
            name="Crédito QA",
            card_type=PaymentCard.CardType.CREDIT,
            closing_day=20,
            due_day=26,
            paying_account=self.account,
        )
        self.client.force_login(self.user)

    def _previous_closing(self):
        last_month_day = timezone.localdate().replace(day=1) - timedelta(days=1)
        return last_month_day.replace(day=20)

    def _create_transaction(self, closing):
        return CardTransaction.objects.create(
            user=self.user,
            card=self.card,
            category=self.category,
            description="Assinatura QA",
            amount=Decimal("120.00"),
            purchase_date=closing - timedelta(days=2),
            status=CardTransaction.Status.CONFIRMED,
        )

    def _close_invoice(self):
        closing = self._previous_closing()
        self._create_transaction(closing)
        response = self.client.post(
            reverse("card_invoice_close", args=[self.card.pk]),
            {"closing_date": closing.isoformat()},
        )
        self.assertEqual(response.status_code, 302)
        return CardInvoice.objects.get(user=self.user)

    def test_close_payment_cancel_and_void_are_audited(self):
        invoice = self._close_invoice()

        entry = CardInvoiceAudit.objects.get(invoice=invoice)
        self.assertEqual(entry.action, CardInvoiceAudit.Action.CLOSED)
        self.assertEqual(entry.after["amount"], "120.00")
        self.assertEqual(entry.after["status"], "Fechada")
        self.assertIsNone(entry.before)

        paid_date = timezone.localdate()
        response = self.client.post(
            reverse("card_invoice_payment", args=[invoice.pk]),
            {"account": self.account.pk, "paid_date": paid_date.isoformat()},
        )
        self.assertEqual(response.status_code, 302)
        payment = CardInvoicePayment.objects.get(invoice=invoice)
        payment_entry = CardInvoicePaymentAudit.objects.get(payment=payment)
        self.assertEqual(payment_entry.action, CardInvoicePaymentAudit.Action.CREATED)
        self.assertEqual(payment_entry.after["amount"], "120.00")
        self.assertEqual(payment_entry.after["status"], "Registrado")

        response = self.client.post(
            reverse("card_invoice_payment", args=[invoice.pk]),
            {"account": self.account.pk, "paid_date": invoice.closing_date.isoformat()},
        )
        self.assertEqual(response.status_code, 302)
        updated = CardInvoicePaymentAudit.objects.get(
            payment=payment, action=CardInvoicePaymentAudit.Action.UPDATED
        )
        self.assertEqual(updated.before["paid_date"], paid_date.isoformat())
        self.assertEqual(updated.after["paid_date"], invoice.closing_date.isoformat())

        response = self.client.post(
            reverse("card_invoice_payment_cancel", args=[invoice.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(CardInvoicePayment.objects.get(pk=payment.pk).is_cancelled)
        cancelled = CardInvoicePaymentAudit.objects.get(
            payment=payment, action=CardInvoicePaymentAudit.Action.CANCELLED
        )
        self.assertEqual(cancelled.before["status"], "Registrado")
        self.assertEqual(cancelled.after["status"], "Cancelado")

        response = self.client.post(
            reverse("card_invoice_cancel", args=[invoice.pk])
        )
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_cancelled)
        voided = CardInvoiceAudit.objects.get(
            invoice=invoice, action=CardInvoiceAudit.Action.VOIDED
        )
        self.assertEqual(voided.before["status"], "Fechada")
        self.assertEqual(voided.after["status"], "Anulada")
        self.assertIsNotNone(voided.after["voided_at"])

    def test_history_page_shows_entries_and_limits_access(self):
        invoice = self._close_invoice()

        response = self.client.get(reverse("card_invoice_history", args=[invoice.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Histórico da fatura")
        self.assertContains(response, "Fechada")
        self.assertContains(response, "R$ 120,00")
        self.assertContains(response, invoice.due_date.strftime("%d/%m/%Y"))

        self.client.force_login(self.other_user)
        response = self.client.get(reverse("card_invoice_history", args=[invoice.pk]))
        self.assertEqual(response.status_code, 404)

    def test_invoice_list_links_to_history(self):
        invoice = self._close_invoice()

        response = self.client.get(
            reverse("card_invoice_list"),
            {"mes": invoice.due_date.month, "ano": invoice.due_date.year},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("card_invoice_history", args=[invoice.pk]))

    def test_active_payment_blocks_void_and_voided_invoice_cannot_be_paid(self):
        invoice = self._close_invoice()
        self.client.post(
            reverse("card_invoice_payment", args=[invoice.pk]),
            {"account": self.account.pk, "paid_date": timezone.localdate().isoformat()},
        )

        response = self.client.post(reverse("card_invoice_cancel", args=[invoice.pk]))
        self.assertEqual(response.status_code, 302)
        invoice.refresh_from_db()
        self.assertFalse(invoice.is_cancelled)
        self.assertFalse(
            CardInvoiceAudit.objects.filter(
                invoice=invoice, action=CardInvoiceAudit.Action.VOIDED
            ).exists()
        )

        self.client.post(reverse("card_invoice_payment_cancel", args=[invoice.pk]))
        self.client.post(reverse("card_invoice_cancel", args=[invoice.pk]))
        invoice.refresh_from_db()
        self.assertTrue(invoice.is_cancelled)

        response = self.client.get(reverse("card_invoice_payment", args=[invoice.pk]))
        self.assertEqual(response.status_code, 404)
