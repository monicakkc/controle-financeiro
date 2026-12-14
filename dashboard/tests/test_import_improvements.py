from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dashboard.models import (
    CardTransaction,
    Category,
    CsvImportBatch,
    CsvImportCategoryRule,
    FinancialAccount,
    FinancialMovement,
    FinancialMovementAudit,
    PaymentCard,
)
from dashboard.views import CSV_IMPORT_SOURCE, _preview_csv_batch


class ImportPreviewImprovementTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="imp9-owner", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta importação QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.food = Category.objects.create(user=self.user, name="Mercado QA", kind=Category.Kind.EXPENSE)
        self.other_food = Category.objects.create(
            user=self.user, name="Outras despesas QA", kind=Category.Kind.EXPENSE
        )
        self.client.force_login(self.user)

    def _batch(self, rows, mapping_extra=None, file_format=CsvImportBatch.FileFormat.CSV):
        mapping = {
            "date_column": "Data",
            "description_column": "Descricao",
            "amount_column": "Valor",
            "reference_column": "",
            "date_format": "dmy",
            "amount_mode": "negative_expense",
            "default_category_id": "",
        }
        mapping.update(mapping_extra or {})
        return CsvImportBatch.objects.create(
            user=self.user,
            account=self.account,
            file_name="extrato-qa.csv",
            file_format=file_format,
            headers=["Data", "Descricao", "Valor"] if rows and "Data" in rows[0] else ["DTPOSTED", "NAME", "TRNAMT", "FITID"],
            rows=rows,
            row_count=len(rows),
            mapping=mapping,
            status=CsvImportBatch.Status.MAPPED,
        )

    def test_memory_priority_exact_similar_then_default_with_confidence(self):
        CsvImportCategoryRule.objects.create(
            user=self.user,
            kind=Category.Kind.EXPENSE,
            description_key="mercado livre",
            category=self.food,
        )
        batch = self._batch(
            [
                {"Data": "10/12/2026", "Descricao": "Mercado Livre", "Valor": "-50,00"},
                {"Data": "11/12/2026", "Descricao": "Mercado Livre Compra 9988", "Valor": "-60,00"},
                {"Data": "12/12/2026", "Descricao": "Padaria Central", "Valor": "-5,00"},
            ],
            mapping_extra={"default_category_id": str(self.other_food.pk)},
        )

        preview = _preview_csv_batch(batch)

        self.assertEqual(preview[0]["category"], self.food)
        self.assertEqual(preview[0]["confidence"], 100)
        self.assertEqual(preview[0]["category_source"], "memória")
        self.assertEqual(preview[1]["category"], self.food)
        self.assertEqual(preview[1]["category_source"], "memória (similar)")
        self.assertEqual(preview[1]["confidence"], 50)
        self.assertEqual(preview[2]["category"], self.other_food)
        self.assertEqual(preview[2]["category_source"], "padrão")

    def test_duplicate_tolerance_two_days(self):
        FinancialMovement.objects.create(
            user=self.user,
            description="Mercado XYZ",
            normalized_description="mercado xyz",
            amount=Decimal("50.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 12, 10),
            settlement_date=date(2026, 12, 10),
            account=self.account,
            category=self.food,
        )
        batch = self._batch([
            {"Data": "12/12/2026", "Descricao": "Mercado XYZ", "Valor": "-50,00"},
            {"Data": "13/12/2026", "Descricao": "Mercado XYZ", "Valor": "-50,00"},
        ])

        preview = _preview_csv_batch(batch)

        self.assertTrue(preview[0]["duplicate"])
        self.assertIn("tolerância de 2 dias", preview[0]["duplicate_reason"])
        self.assertIn("10/12/2026", preview[0]["duplicate_reason"])
        # 13/12 está a 3 dias do lançamento existente: não é duplicidade.
        self.assertFalse(preview[1]["duplicate"])

    def test_bulk_category_applies_and_clears(self):
        batch = self._batch([
            {"Data": "10/12/2026", "Descricao": "Loja sem categoria", "Valor": "-30,00"},
        ])

        response = self.client.post(
            reverse("csv_import_bulk_category", args=[batch.pk]),
            {"action": "apply", "bulk_category": str(self.food.pk)},
        )
        self.assertEqual(response.status_code, 302)
        batch.refresh_from_db()
        preview = _preview_csv_batch(batch)
        self.assertEqual(preview[0]["category"], self.food)
        self.assertEqual(preview[0]["category_source"], "aplicação em lote")

        self.client.post(
            reverse("csv_import_bulk_category", args=[batch.pk]),
            {"action": "clear"},
        )
        batch.refresh_from_db()
        preview = _preview_csv_batch(batch)
        self.assertIsNone(preview[0]["category"])


class CardOfxImportTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="imp9-card", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta importação cartão QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.category = Category.objects.create(
            user=self.user, name="Compras QA", kind=Category.Kind.EXPENSE
        )
        self.card = PaymentCard.objects.create(
            user=self.user,
            name="Crédito importação QA",
            card_type=PaymentCard.CardType.CREDIT,
            closing_day=20,
            due_day=26,
            paying_account=self.account,
        )
        self.client.force_login(self.user)

    def _card_batch(self):
        rows = [
            {
                "DTPOSTED": "20261210", "NAME": "Loja QA", "TRNAMT": "-80.00",
                "FITID": "cc-1", "TRNTYPE": "DEBIT", "_kind": "credit_card",
            },
            {
                "DTPOSTED": "20261211", "NAME": "Pagamento recebido", "TRNAMT": "500.00",
                "FITID": "cc-2", "TRNTYPE": "PAYMENT", "_kind": "credit_card",
            },
        ]
        return CsvImportBatch.objects.create(
            user=self.user,
            account=self.account,
            file_name="fatura-qa.ofx",
            file_format=CsvImportBatch.FileFormat.OFX,
            headers=["DTPOSTED", "NAME", "TRNAMT", "FITID"],
            rows=rows,
            row_count=len(rows),
            mapping={
                "date_column": "DTPOSTED",
                "description_column": "NAME",
                "amount_column": "TRNAMT",
                "reference_column": "FITID",
                "date_format": "ymd",
                "amount_mode": "negative_expense",
                "default_category_id": "",
                "target_card_id": str(self.card.pk),
            },
            status=CsvImportBatch.Status.MAPPED,
        )

    def test_card_ofx_imports_purchases_and_skips_payment(self):
        batch = self._card_batch()

        response = self.client.post(
            reverse("csv_import_commit", args=[batch.pk]),
            {
                "selected_rows": ["0", "1"],
                f"category_0": str(self.category.pk),
            },
        )

        self.assertEqual(response.status_code, 302)
        batch.refresh_from_db()
        self.assertEqual(batch.status, CsvImportBatch.Status.IMPORTED)
        self.assertEqual(batch.imported_count, 1)
        transaction = CardTransaction.objects.get(user=self.user)
        self.assertEqual(transaction.amount, Decimal("80.00"))
        self.assertEqual(transaction.card, self.card)
        self.assertEqual(transaction.audit_entries.count(), 1)
        outcomes = batch.mapping["outcomes"]
        self.assertEqual(outcomes["0"]["outcome"], "importada")
        self.assertEqual(outcomes["0"]["category"], "Compras QA")
        self.assertEqual(outcomes["1"]["reason"], "pagamento ou estorno da fatura")
        self.assertEqual(len(batch.mapping["imported_card_transaction_ids"]), 1)

    def test_undo_cancels_card_purchases_with_audit(self):
        batch = self._card_batch()
        self.client.post(
            reverse("csv_import_commit", args=[batch.pk]),
            {"selected_rows": ["0"], "category_0": str(self.category.pk)},
        )

        response = self.client.post(reverse("csv_import_undo", args=[batch.pk]))

        self.assertEqual(response.status_code, 302)
        batch.refresh_from_db()
        self.assertEqual(batch.status, CsvImportBatch.Status.UNDONE)
        transaction = CardTransaction.objects.get(user=self.user)
        self.assertEqual(transaction.status, CardTransaction.Status.CANCELLED)
        self.assertEqual(transaction.audit_entries.count(), 2)


class UndoAndReportTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="imp9-undo", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta undo QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.movement = FinancialMovement.objects.create(
            user=self.user,
            description="Importada QA",
            normalized_description="importada qa",
            amount=Decimal("25.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.CONFIRMED,
            source=FinancialMovement.Source.IMPORT,
            competence_date=date(2026, 12, 10),
            settlement_date=date(2026, 12, 10),
            account=self.account,
            external_source=CSV_IMPORT_SOURCE,
            external_reference="ref-qa-undo-1",
        )
        FinancialMovementAudit.objects.create(
            user=self.user,
            movement=self.movement,
            action=FinancialMovementAudit.Action.CREATED,
            after={"description": "Importada QA"},
        )
        self.batch = CsvImportBatch.objects.create(
            user=self.user,
            account=self.account,
            file_name="extrato-undo.csv",
            headers=["Data", "Descricao", "Valor"],
            rows=[{"Data": "10/12/2026", "Descricao": "Importada QA", "Valor": "-25,00"}],
            row_count=1,
            mapping={
                "date_column": "Data",
                "description_column": "Descricao",
                "amount_column": "Valor",
                "reference_column": "",
                "date_format": "dmy",
                "amount_mode": "negative_expense",
                "default_category_id": "",
                "imported_external_references": ["ref-qa-undo-1"],
                "imported_card_transaction_ids": [],
                "outcomes": {"0": {"outcome": "importada", "reason": "", "category": ""}},
            },
            status=CsvImportBatch.Status.IMPORTED,
            imported_count=1,
            imported_at=timezone.now(),
        )
        self.client.force_login(self.user)

    def test_undo_cancels_movements_with_audit(self):
        response = self.client.post(reverse("csv_import_undo", args=[self.batch.pk]))

        self.assertEqual(response.status_code, 302)
        self.movement.refresh_from_db()
        self.batch.refresh_from_db()
        self.assertEqual(self.movement.status, FinancialMovement.Status.CANCELLED)
        self.assertEqual(self.movement.audit_entries.count(), 2)
        self.assertEqual(self.batch.status, CsvImportBatch.Status.UNDONE)

    def test_report_page_and_csv(self):
        page = self.client.get(reverse("csv_import_report", args=[self.batch.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Importada QA")
        self.assertContains(page, "importada")

        csv_response = self.client.get(
            reverse("csv_import_report", args=[self.batch.pk]),
            {"format": "csv"},
        )
        self.assertEqual(csv_response.status_code, 200)
        self.assertTrue(csv_response["Content-Type"].startswith("text/csv"))
        content = csv_response.content.decode("utf-8-sig")
        self.assertIn("Importada QA", content)
        self.assertIn("importada", content)


class ConversationImprovementsTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="text9-owner", password="qa-test-password")
        self.account = FinancialAccount.objects.create(
            user=self.user,
            name="Conta texto QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.category = Category.objects.create(
            user=self.user, name="Mercado texto QA", kind=Category.Kind.EXPENSE
        )
        self.salary = Category.objects.create(
            user=self.user, name="Salário texto QA", kind=Category.Kind.INCOME
        )
        self.client.force_login(self.user)

    def test_boleto_with_day_of_month_and_confidence(self):
        response = self.client.post(
            reverse("conversation_entry"),
            {"text": "Vou pagar o boleto do aluguel R$ 1500 com vencimento dia 20"},
        )

        self.assertEqual(response.status_code, 200)
        today = timezone.localdate()
        expected_day = date(today.year, today.month, 20)
        if expected_day <= today:
            expected_day = date(today.year + (today.month == 12), 1 if today.month == 12 else today.month + 1, 20)
        initial = response.context["form"].initial
        self.assertEqual(initial["competence_date"], expected_day)
        self.assertEqual(initial["movement_type"], FinancialMovement.MovementType.EXPENSE)
        confidence = {item["label"]: item["level"] for item in response.context["confidence"]}
        self.assertEqual(confidence["Data"], "Média")
        self.assertEqual(confidence["Conta"], "Baixa")
        self.assertTrue(any("Confiança baixa" in hint for hint in response.context["hints"]))

    def test_pix_received_is_income(self):
        response = self.client.post(
            reverse("conversation_entry"),
            {"text": f"Recebi um pix de R$ 300 hoje na conta {self.account.name}"},
        )

        self.assertEqual(response.status_code, 200)
        initial = response.context["form"].initial
        self.assertEqual(initial["movement_type"], FinancialMovement.MovementType.INCOME)
        self.assertEqual(str(initial["account"]), str(self.account.pk))

    def test_confirm_then_undo_last_action(self):
        text = f"Paguei R$ 84,90 {self.category.name} hoje na conta {self.account.name}"
        preview = self.client.post(reverse("conversation_entry"), {"text": text})
        self.assertEqual(preview.status_code, 200)

        today = timezone.localdate()
        confirm = self.client.post(reverse("conversation_entry"), {
            "step": "confirm",
            "entry_kind": "movement",
            "original_text": text,
            "description": "Despesa texto QA",
            "movement_type": FinancialMovement.MovementType.EXPENSE,
            "amount": "84.90",
            "competence_date": today.isoformat(),
            "due_date": "",
            "settlement_date": today.isoformat(),
            "account": str(self.account.pk),
            "destination_account": "",
            "category": str(self.category.pk),
            "status": FinancialMovement.Status.CONFIRMED,
        })
        self.assertEqual(confirm.status_code, 302)
        movement = FinancialMovement.objects.get(user=self.user, description="Despesa texto QA")
        self.assertEqual(movement.source, FinancialMovement.Source.CONVERSATION)

        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "Último lançamento por texto")
        self.assertContains(dashboard, "Desfazer")

        undo = self.client.post(reverse("conversation_undo"))
        self.assertEqual(undo.status_code, 302)
        movement.refresh_from_db()
        self.assertEqual(movement.status, FinancialMovement.Status.CANCELLED)
        self.assertEqual(movement.audit_entries.count(), 2)

        dashboard = self.client.get(reverse("dashboard"))
        self.assertIsNone(dashboard.context["last_conversation_action"])
        self.assertNotContains(dashboard, "Último lançamento por texto</h2>")
