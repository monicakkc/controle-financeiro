"""Lançar por texto (Fases A+B+C): cartão, linguagem flexível e prévia guiada."""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from dashboard.forms import CardPurchaseForm
from dashboard.models import (
    CardPurchase,
    CardTransaction,
    Category,
    CsvImportCategoryRule,
    FinancialAccount,
    FinancialMovement,
    PaymentCard,
)
from dashboard.views import _parse_conversation_entry


class ConversationParserBase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="texto-owner", password="qa-test-password")
        self.santander = FinancialAccount.objects.create(
            user=self.user, name="Conta Santander", account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("1000.00"), opening_date=date(2026, 1, 1),
        )
        self.nubank_account = FinancialAccount.objects.create(
            user=self.user, name="Conta Nubank", account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"), opening_date=date(2026, 1, 1),
        )
        self.nubank_card = PaymentCard.objects.create(
            user=self.user, name="Nubank", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("10000.00"), closing_day=20, due_day=26,
            paying_account=self.santander,
        )
        self.itau_card = PaymentCard.objects.create(
            user=self.user, name="Itaú", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("5000.00"), closing_day=10, due_day=16,
            paying_account=self.santander,
        )
        self.alimentacao = Category.objects.create(
            user=self.user, name="Alimentação", kind=Category.Kind.EXPENSE
        )
        self.moradia = Category.objects.create(
            user=self.user, name="Moradia", kind=Category.Kind.EXPENSE
        )
        self.salario = Category.objects.create(
            user=self.user, name="Salário", kind=Category.Kind.INCOME
        )

    def parse(self, text):
        return _parse_conversation_entry(text, self.user)


class CardRoutingTests(ConversationParserBase):
    def test_paguei_no_cartao_eh_compra_no_cartao(self):
        parsed = self.parse("Paguei R$ 84,90 no mercado hoje no cartão Nubank")
        self.assertEqual(parsed["kind"], "card_purchase")
        self.assertEqual(parsed["card"], self.nubank_card)
        self.assertEqual(parsed["initial"]["status"], CardPurchase.Status.CONFIRMED)
        description = parsed["initial"]["description"].lower()
        self.assertIn("mercado", description)
        self.assertNotIn("nubank", description)
        self.assertNotIn("84", description)

    def test_gastei_no_credito_eh_cartao(self):
        parsed = self.parse("Gastei R$ 200 no crédito Itaú ontem")
        self.assertEqual(parsed["kind"], "card_purchase")
        self.assertEqual(parsed["card"], self.itau_card)
        self.assertEqual(parsed["initial"]["purchase_date"], timezone.localdate() - timedelta(days=1))

    def test_parcelei_no_cartao_com_parcelas(self):
        parsed = self.parse("Parcelei R$ 900 em 10x no cartão Itaú hoje")
        self.assertEqual(parsed["kind"], "card_purchase")
        self.assertEqual(parsed["initial"]["installment_count"], 10)

    def test_conta_explicita_vence_marca_do_cartao(self):
        parsed = self.parse("Paguei R$ 50 no mercado hoje na conta Nubank")
        self.assertEqual(parsed["kind"], "movement")
        self.assertEqual(parsed["account"], self.nubank_account)

    def test_marca_pelada_comprei_vai_pro_cartao_e_sugere_conta(self):
        parsed = self.parse("Comprei R$ 100 no Nubank hoje")
        self.assertEqual(parsed["kind"], "card_purchase")
        self.assertEqual(parsed["card"], self.nubank_card)
        suggested_accounts = [a.name for a in parsed["suggestions"]["accounts"]]
        self.assertIn("Conta Nubank", suggested_accounts)

    def test_cartao_parcial_vira_sugestao_sem_preencher(self):
        PaymentCard.objects.create(
            user=self.user, name="Inter Gold", card_type=PaymentCard.CardType.CREDIT,
            credit_limit=Decimal("3000.00"), closing_day=15, due_day=21,
            paying_account=self.santander,
        )
        parsed = self.parse("Comprei R$ 300 no cartão Inter hoje")
        self.assertEqual(parsed["kind"], "card_purchase")
        self.assertIsNone(parsed["card"])
        self.assertEqual(parsed["confidence"]["Cartão"], "Baixa")
        self.assertEqual([c.name for c in parsed["suggestions"]["cards"]], ["Inter Gold"])


class FlexibleLanguageTests(ConversationParserBase):
    def test_casamento_parcial_de_conta(self):
        parsed = self.parse("Recebi R$ 1000 de salário hoje na Santander")
        self.assertEqual(parsed["kind"], "movement")
        self.assertEqual(parsed["account"], self.santander)
        self.assertEqual(parsed["category"], self.salario)

    def test_valor_com_ponto_decimal(self):
        parsed = self.parse("Paguei R$ 1200.00 no mercado hoje na conta Santander")
        self.assertEqual(parsed["initial"]["amount"], Decimal("1200.00"))

    def test_valor_por_extenso_com_centavos(self):
        parsed = self.parse(
            "Comprei oitenta e quatro reais e noventa centavos no mercado hoje na conta Santander"
        )
        self.assertEqual(parsed["initial"]["amount"], Decimal("84.90"))

    def test_valor_reais_e_centavos_digitos(self):
        parsed = self.parse("Paguei 84 reais e 90 centavos no mercado hoje na conta Santander")
        self.assertEqual(parsed["initial"]["amount"], Decimal("84.90"))

    def test_dia_de_janeiro_previsto(self):
        parsed = self.parse("Vou pagar o aluguel de R$ 1800 dia 15 de janeiro na conta Santander")
        today = timezone.localdate()
        expected = date(today.year, 1, 15)
        if expected <= today:
            expected = date(today.year + 1, 1, 15)
        self.assertEqual(parsed["initial"]["competence_date"], expected)
        self.assertEqual(parsed["confidence"]["Data"], "Média")

    def test_infinitivo_sem_vou_com_dia_futuro(self):
        parsed = self.parse("Pagar aluguel de R$ 1800 dia 20 na conta Santander")
        self.assertEqual(parsed["initial"]["movement_type"], FinancialMovement.MovementType.EXPENSE)
        self.assertEqual(parsed["initial"]["status"], FinancialMovement.Status.PLANNED)
        today = timezone.localdate()
        expected = date(today.year, today.month, min(20, 28))
        if expected <= today:
            expected = date(
                today.year + (today.month == 12), 1 if today.month == 12 else today.month + 1, expected.day
            )
        self.assertEqual(parsed["initial"]["competence_date"], expected)

    def test_dia_da_semana_realizado(self):
        weekdays = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]
        today = timezone.localdate()
        parsed = self.parse(
            f"Recebi R$ 1000 de salário na {weekdays[today.weekday()]} na conta Santander"
        )
        self.assertEqual(parsed["initial"]["competence_date"], today)

    def test_categoria_por_palavra_chave(self):
        parsed = self.parse("Paguei R$ 50 no mercado hoje na conta Santander")
        self.assertEqual(parsed["category"], self.alimentacao)
        self.assertEqual(parsed["confidence"]["Categoria"], "Média")

    def test_categoria_por_historico(self):
        FinancialMovement.objects.create(
            user=self.user, description="Barbearia do Leo", amount=Decimal("45.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=date(2026, 2, 10), settlement_date=date(2026, 2, 10),
            account=self.santander, category=self.moradia,
        )
        parsed = self.parse("Paguei R$ 45 na barbearia do Leo hoje na conta Santander")
        self.assertEqual(parsed["category"], self.moradia)


class GuidedPreviewTests(ConversationParserBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def test_preview_converte_movimento_para_cartao(self):
        text = "Paguei R$ 84,90 no mercado hoje na conta Santander"
        preview = self.client.post(reverse("conversation_entry"), {"text": text})
        self.assertEqual(preview.context["entry_kind"], "movement")

        converted = self.client.post(
            reverse("conversation_entry"),
            {"text": text, "step": "preview", "convert_kind": "card_purchase"},
        )
        self.assertEqual(converted.status_code, 200)
        self.assertEqual(converted.context["entry_kind"], "card_purchase")
        self.assertIsInstance(converted.context["form"], CardPurchaseForm)
        self.assertEqual(converted.context["form"].initial["total_amount"], Decimal("84.90"))
        self.assertContains(converted, "Era na conta")

    def test_preview_mostra_chips_de_correcao(self):
        response = self.client.post(
            reverse("conversation_entry"),
            {"text": "Paguei R$ 50 no mercado hoje na conta Santander"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-target="id_category"')
        self.assertContains(response, "Alimentação")
        self.assertContains(response, "Era uma compra no cartão")

    def test_confirmar_aprende_categoria(self):
        text = "Paguei R$ 42,90 no mercado hoje na conta Santander"
        preview = self.client.post(reverse("conversation_entry"), {"text": text})
        self.assertEqual(preview.status_code, 200)
        today = timezone.localdate()
        confirm = self.client.post(reverse("conversation_entry"), {
            "step": "confirm",
            "entry_kind": "movement",
            "original_text": text,
            "description": preview.context["form"].initial["description"],
            "movement_type": FinancialMovement.MovementType.EXPENSE,
            "amount": "42.90",
            "competence_date": today.isoformat(),
            "due_date": "",
            "settlement_date": today.isoformat(),
            "account": str(self.santander.pk),
            "destination_account": "",
            "category": str(self.alimentacao.pk),
            "status": FinancialMovement.Status.CONFIRMED,
        })
        self.assertEqual(confirm.status_code, 302)
        rule = CsvImportCategoryRule.objects.get(user=self.user, kind=Category.Kind.EXPENSE)
        self.assertEqual(rule.category, self.alimentacao)
        self.assertIn("mercado", rule.description_key)


class VoiceButtonTests(TestCase):
    """Botão de microfone: permissão pedida no clique, sem texto 'Ditar'."""

    def test_permission_flow_and_icon_button(self):
        js_path = Path(settings.BASE_DIR) / "static" / "js" / "conversation_voice.js"
        js = js_path.read_text(encoding="utf-8")
        self.assertIn("getUserMedia({ audio: true })", js)
        self.assertIn("webkitSpeechRecognition", js)
        self.assertIn("toque no botão do microfone de novo", js)
        self.assertNotIn('"🎙 Ditar"', js)
        self.assertIn('dictateButton.textContent = "🎙"', js)

        button_markup = (
            'class="secondary-button voice-button" id="voice-toggle" type="button" '
            'disabled aria-label="Ditar" title="Ditar">🎙</button>'
        )
        for template_name in ("dashboard/home.html", "dashboard/conversation_entry.html"):
            template_path = Path(settings.BASE_DIR) / "templates" / template_name
            content = template_path.read_text(encoding="utf-8")
            self.assertIn(button_markup, content, template_name)
            self.assertIn("conversation_voice.js", content, template_name)
