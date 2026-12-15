from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from django.utils import timezone
from decimal import Decimal
import unicodedata

from .models import CardInvoice, CardInvoicePayment, CardPurchase, CardTransaction, Category, CsvImportBatch, CsvImportCategoryRule, Debt, DebtPayment, FinancialAccount, FinancialGoal, GoalContribution, FinancialMovement, MonthlyBudget, MonthlyBudgetRecurrence, PaymentCard, PrepaidCardEntry, RecurringMovement

User = get_user_model()


ZERO = Decimal("0.00")


def _brl_value(value):
    """Formata Decimal como moeda pt-BR (milhar com ponto, vírgula decimal)."""
    return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _open_card_usage(user, card, exclude_purchase_plan_pk=None, exclude_transaction_pk=None):
    """Compras confirmadas do cartão ainda não cobertas por pagamento de fatura."""
    transactions = CardTransaction.objects.filter(
        user=user, card=card, status=CardTransaction.Status.CONFIRMED
    )
    payments = CardInvoicePayment.objects.filter(user=user, invoice__card=card, is_cancelled=False)
    if exclude_purchase_plan_pk is not None:
        transactions = transactions.exclude(purchase_plan_id=exclude_purchase_plan_pk)
        payments = payments.exclude(invoice__lines__transaction__purchase_plan_id=exclude_purchase_plan_pk)
    if exclude_transaction_pk is not None:
        transactions = transactions.exclude(pk=exclude_transaction_pk)
        payments = payments.exclude(invoice__lines__transaction_id=exclude_transaction_pk)
    charged = transactions.aggregate(total=Sum("amount"))["total"] or ZERO
    paid = payments.aggregate(total=Sum("amount"))["total"] or ZERO
    return charged - paid


def _unique_email(cleaned_email, exclude_pk=None):
    queryset = User.objects.filter(email__iexact=cleaned_email)
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    if queryset.exists():
        raise ValidationError("Este email já está cadastrado em outra conta.")
    return cleaned_email


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(
        label="Email de recuperação",
        help_text="Será usado apenas para recuperar o acesso caso você esqueça a senha.",
    )

    class Meta:
        model = User
        fields = ("username", "email")
        labels = {"username": "Nome de usuário"}

    def clean_email(self):
        return _unique_email(self.cleaned_data["email"].strip().lower())

    def _post_clean(self):
        super()._post_clean()
        # O UserCreationForm anexa os erros dos validadores de senha ao campo de
        # confirmação; na tela eles devem ficar no campo "Senha" (a divergência
        # entre os dois campos continua apontada na confirmação).
        password2_errors = list(self.errors.get("password2", []))
        if password2_errors:
            remaining = []
            moved = []
            for error in password2_errors:
                message = getattr(error, "message", str(error))
                if "correspondem" in message or "coincidem" in message:
                    remaining.append(error)
                else:
                    moved.append(message)
            self.errors.pop("password2", None)
            for message in moved:
                self.add_error("password1", message)
            if remaining:
                self.errors["password2"] = remaining


class ProfileEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")
        labels = {
            "first_name": "Nome",
            "last_name": "Sobrenome",
            "email": "Email de recuperação",
        }
        widgets = {
            "first_name": forms.TextInput(attrs={"placeholder": "Seu nome", "autocomplete": "given-name"}),
            "last_name": forms.TextInput(attrs={"placeholder": "Seu sobrenome", "autocomplete": "family-name"}),
            "email": forms.EmailInput(attrs={"placeholder": "voce@exemplo.com", "autocomplete": "email"}),
        }

    def clean_email(self):
        return _unique_email(self.cleaned_data["email"].strip().lower(), exclude_pk=self.instance.pk)



class RecurringMovementForm(forms.ModelForm):
    movement_type = forms.ChoiceField(
        label="Tipo",
        choices=[
            (FinancialMovement.MovementType.INCOME, "Receita"),
            (FinancialMovement.MovementType.EXPENSE, "Despesa"),
            (FinancialMovement.MovementType.TRANSFER, "Transferência própria"),
        ],
    )

    class Meta:
        model = RecurringMovement
        fields = (
            "description",
            "movement_type",
            "amount",
            "account",
            "destination_account",
            "category",
            "day_of_month",
            "start_date",
            "end_date",
            "note",
        )
        labels = {
            "description": "Descrição",
            "amount": "Valor",
            "account": "Conta",
            "destination_account": "Conta de destino (transferência)",
            "category": "Categoria (não vale para transferência)",
            "day_of_month": "Dia do mês",
            "start_date": "Início",
            "end_date": "Término (opcional)",
            "note": "Observação",
        }
        widgets = {
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "day_of_month": forms.NumberInput(attrs={"min": "1", "max": "31", "step": "1", "inputmode": "numeric"}),
            "start_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "end_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account"].queryset = FinancialAccount.objects.filter(user=user, is_active=True).order_by("name")
        self.fields["destination_account"].queryset = FinancialAccount.objects.filter(user=user, is_active=True).order_by("name")
        self.fields["category"].queryset = Category.objects.filter(user=user, is_active=True).order_by("kind", "name")


class FinancialAccountForm(forms.ModelForm):
    class Meta:
        model = FinancialAccount
        fields = ("name", "account_type", "opening_balance", "opening_date")
        labels = {
            "name": "Nome da conta",
            "account_type": "Tipo",
            "opening_balance": "Saldo de abertura",
            "opening_date": "Data-base do saldo",
        }
        widgets = {
            "opening_balance": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "opening_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def clean(self):
        cleaned = super().clean()
        name = cleaned.get("name")
        user_id = getattr(self.instance, "user_id", None)
        if name and user_id:
            existing = FinancialAccount.objects.filter(user_id=user_id, name__iexact=name)
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error("name", "Já existe uma conta com este nome.")
        return cleaned


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "kind", "parent")
        labels = {"name": "Nome da categoria", "kind": "Tipo", "parent": "Categoria superior (opcional)"}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        parents = Category.objects.filter(user=user, is_active=True)
        if self.instance.pk and self.instance.parent_id:
            parents = parents | Category.objects.filter(user=user, pk=self.instance.parent_id)
        self.fields["parent"].queryset = parents
        self.fields["parent"].required = False

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get("kind")
        parent = cleaned.get("parent")
        if parent and kind and parent.kind != kind:
            self.add_error("parent", "A categoria superior deve ter o mesmo tipo.")
        name = cleaned.get("name")
        if name and kind:
            existing = Category.objects.filter(user=self.user, kind=kind, name__iexact=name)
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error("name", "Já existe uma categoria com este nome neste tipo.")
        return cleaned


class FinancialMovementForm(forms.ModelForm):
    class Meta:
        model = FinancialMovement
        fields = (
            "description",
            "movement_type",
            "amount",
            "adjustment_direction",
            "competence_date",
            "due_date",
            "settlement_date",
            "account",
            "destination_account",
            "category",
            "status",
        )
        labels = {
            "description": "Descrição",
            "movement_type": "Tipo de movimentação",
            "amount": "Valor",
            "adjustment_direction": "Direção do ajuste (só para ajuste de saldo)",
            "competence_date": "Data de competência",
            "due_date": "Vencimento (opcional)",
            "settlement_date": "Data de liquidação (opcional)",
            "account": "Conta de origem / conta usada",
            "destination_account": "Conta de destino (transferência)",
            "category": "Categoria",
            "status": "Estado",
        }
        widgets = {
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "competence_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "due_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "settlement_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["account"].queryset = FinancialAccount.objects.filter(user=user, is_active=True)
        self.fields["destination_account"].queryset = FinancialAccount.objects.filter(user=user, is_active=True)
        self.fields["category"].queryset = Category.objects.filter(user=user, is_active=True)
        self.fields["category"].required = False
        self.fields["account"].required = False
        self.fields["destination_account"].required = False
        self.fields["adjustment_direction"].required = False
        self.fields["due_date"].required = False
        self.fields["settlement_date"].required = False

    def clean(self):
        cleaned = super().clean()
        movement_type = cleaned.get("movement_type")
        destination = cleaned.get("destination_account")
        category = cleaned.get("category")

        if movement_type == FinancialMovement.MovementType.TRANSFER:
            # Origem/destino (faltando ou iguais) são validados uma única vez no
            # model.clean(); repetir aqui duplicava a mensagem na tela.
            cleaned["category"] = None
        elif destination:
            self.add_error("destination_account", "Use uma conta de destino apenas para transferências.")

        if movement_type == FinancialMovement.MovementType.ADJUSTMENT:
            if not cleaned.get("adjustment_direction"):
                self.add_error(
                    "adjustment_direction",
                    "Informe se este ajuste aumenta ou reduz o saldo da conta.",
                )
            # Ajuste sem conta — ou confirmado sem liquidação — salvava sem
            # mexer no saldo (parecia não funcionar). Conta é obrigatória e,
            # confirmado, a liquidação assume a competência para valer já.
            if not cleaned.get("account"):
                self.add_error("account", "Informe a conta que será ajustada.")
            if (
                cleaned.get("status")
                in (FinancialMovement.Status.CONFIRMED, FinancialMovement.Status.RECONCILED)
                and not cleaned.get("settlement_date")
                and cleaned.get("competence_date")
            ):
                cleaned["settlement_date"] = cleaned["competence_date"]
        else:
            cleaned["adjustment_direction"] = None

        if category and movement_type in {
            FinancialMovement.MovementType.INCOME,
            FinancialMovement.MovementType.EXPENSE,
            FinancialMovement.MovementType.REFUND,
        }:
            expected = Category.Kind.INCOME if movement_type == FinancialMovement.MovementType.INCOME else Category.Kind.EXPENSE
            if category.kind != expected:
                self.add_error("category", "Escolha uma categoria compatível com o tipo de movimentação.")

        return cleaned


class ConversationEntryTextForm(forms.Form):
    text = forms.CharField(
        label="O que aconteceu ou está previsto?",
        max_length=800,
        widget=forms.Textarea(attrs={
            "rows": 3,
            "placeholder": "Ex.: Paguei R$ 84,90 no mercado hoje na conta Santander",
            "autocomplete": "off",
        }),
        help_text="Nesta etapa, o texto é interpretado localmente no servidor. Nada é enviado a um serviço externo.",
    )


class MonthlyBudgetForm(forms.ModelForm):
    class Meta:
        model = MonthlyBudget
        fields = ("category", "month", "year", "amount", "note")
        labels = {
            "category": "Categoria",
            "month": "Mês",
            "year": "Ano",
            "amount": "Valor planejado",
            "note": "Observação (opcional)",
        }
        widgets = {
            "month": forms.Select(choices=[(1, "Janeiro"), (2, "Fevereiro"), (3, "Março"), (4, "Abril"), (5, "Maio"), (6, "Junho"), (7, "Julho"), (8, "Agosto"), (9, "Setembro"), (10, "Outubro"), (11, "Novembro"), (12, "Dezembro")]),
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        self.fields["category"].queryset = Category.objects.filter(user=user, is_active=True).order_by("kind", "name")
        self.fields["category"].label_from_instance = lambda category: f"{category.get_kind_display()} · {category.name}"
        self.fields["year"].help_text = "Planos de meses já encerrados ficam bloqueados para preservar o histórico."

    def clean(self):
        cleaned = super().clean()
        year = cleaned.get("year")
        month = cleaned.get("month")
        if year and month:
            from django.utils import timezone

            today = timezone.localdate()
            if (year, month) < (today.year, today.month):
                raise forms.ValidationError("Não é possível criar ou alterar o orçamento de um mês encerrado.")
        category = cleaned.get("category")
        if category and year and month:
            existing = MonthlyBudget.objects.filter(
                user=self.user, category=category, year=year, month=month
            )
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error(
                    "category",
                    "Já existe um plano para esta categoria neste mês. Edite o plano existente.",
                )
        return cleaned


class MonthlyBudgetRecurrenceForm(forms.ModelForm):
    class Meta:
        model = MonthlyBudgetRecurrence
        fields = ("category", "amount", "start_month", "start_year", "end_month", "end_year", "note")
        labels = {
            "category": "Categoria",
            "amount": "Valor mensal",
            "start_month": "Mês de início",
            "start_year": "Ano de início",
            "end_month": "Mês de término (opcional)",
            "end_year": "Ano de término (opcional)",
            "note": "Observação (opcional)",
        }
        widgets = {
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "start_month": forms.Select(choices=MonthlyBudgetForm.Meta.widgets["month"].choices),
            "end_month": forms.Select(choices=[("", "Sem término")] + list(MonthlyBudgetForm.Meta.widgets["month"].choices)),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        self.fields["category"].queryset = Category.objects.filter(user=user, is_active=True).order_by("kind", "name")
        self.fields["category"].label_from_instance = lambda category: f"{category.get_kind_display()} · {category.name}"
        self.fields["end_month"].required = False
        self.fields["end_year"].required = False
        self.fields["start_year"].help_text = "Uma regra nova começa neste mês e não altera meses anteriores."

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get("category")
        start_year = cleaned.get("start_year")
        start_month = cleaned.get("start_month")
        end_year = cleaned.get("end_year")
        end_month = cleaned.get("end_month")
        if not start_year or not start_month:
            return cleaned

        from django.utils import timezone

        today = timezone.localdate()
        if (start_year, start_month) < (today.year, today.month):
            self.add_error("start_month", "A recorrência deve começar no mês atual ou em um mês futuro.")
        if bool(end_year) != bool(end_month):
            self.add_error("end_year", "Informe mês e ano de término juntos, ou deixe os dois vazios.")
        if end_year and end_month and (end_year, end_month) < (start_year, start_month):
            self.add_error("end_month", "O término não pode ser anterior ao início.")

        if category:
            existing_rules = MonthlyBudgetRecurrence.objects.filter(user=self.user, category=category)
            new_end = (end_year, end_month) if end_year and end_month else (9999, 12)
            for rule in existing_rules:
                old_end = (rule.end_year, rule.end_month) if rule.end_year and rule.end_month else (9999, 12)
                overlaps = (start_year, start_month) <= old_end and (rule.start_year, rule.start_month) <= new_end
                if overlaps:
                    self.add_error("category", "Já existe uma recorrência para essa categoria em parte desse período. Encerre a regra anterior antes de criar outra.")
                    break
        return cleaned


class PaymentCardForm(forms.ModelForm):
    class Meta:
        model = PaymentCard
        fields = ("name", "card_type", "credit_limit", "closing_day", "due_day", "paying_account")
        labels = {
            "name": "Nome do cartão",
            "card_type": "Tipo de cartão",
            "credit_limit": "Limite (opcional)",
            "closing_day": "Dia de fechamento da fatura",
            "due_day": "Dia de vencimento",
            "paying_account": "Conta que paga a fatura",
        }
        widgets = {
            "credit_limit": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "closing_day": forms.NumberInput(attrs={"min": "1", "max": "31", "step": "1", "inputmode": "numeric"}),
            "due_day": forms.NumberInput(attrs={"min": "1", "max": "31", "step": "1", "inputmode": "numeric"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        self.fields["paying_account"].queryset = FinancialAccount.objects.filter(user=user, is_active=True).order_by("name")
        self.fields["paying_account"].required = False
        self.fields["credit_limit"].required = False
        self.fields["closing_day"].required = False
        self.fields["due_day"].required = False
        self.fields["card_type"].help_text = "Crédito exige fechamento, vencimento e conta pagadora. Pré-pago não usa esses campos."

    def clean(self):
        cleaned = super().clean()
        card_type = cleaned.get("card_type")
        if card_type == PaymentCard.CardType.CREDIT:
            for field in ("closing_day", "due_day", "paying_account"):
                if not cleaned.get(field):
                    self.add_error(field, "Este campo é obrigatório para cartão de crédito.")
        elif card_type == PaymentCard.CardType.PREPAID:
            for field in ("credit_limit", "closing_day", "due_day", "paying_account"):
                if cleaned.get(field):
                    self.add_error(field, "Deixe este campo vazio para cartão pré-pago.")
        name = cleaned.get("name")
        if name:
            existing = PaymentCard.objects.filter(user=self.user, name__iexact=name)
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error("name", "Já existe um cartão com este nome.")
        return cleaned


class CardTransactionForm(forms.ModelForm):
    class Meta:
        model = CardTransaction
        fields = ("card", "purchase_date", "description", "category", "amount", "status")
        labels = {
            "card": "Cartão de crédito",
            "purchase_date": "Data da compra ou previsão",
            "description": "Descrição da compra",
            "category": "Categoria de despesa",
            "amount": "Valor",
            "status": "Situação",
        }
        help_texts = {
            "status": "Previsões futuras não entram no realizado. Quando a compra acontecer, altere para Realizada.",
        }
        widgets = {
            "purchase_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        cards = PaymentCard.objects.filter(
            user=user, is_active=True, card_type=PaymentCard.CardType.CREDIT
        )
        categories = Category.objects.filter(
            user=user, is_active=True, kind=Category.Kind.EXPENSE
        )
        if self.instance.pk:
            cards = PaymentCard.objects.filter(user=user).filter(
                Q(is_active=True, card_type=PaymentCard.CardType.CREDIT) | Q(pk=self.instance.card_id)
            )
            categories = Category.objects.filter(user=user).filter(
                Q(is_active=True, kind=Category.Kind.EXPENSE) | Q(pk=self.instance.category_id)
            )
        self.fields["card"].queryset = cards.order_by("name")
        self.fields["category"].queryset = categories.order_by("name")
        self.fields["status"].choices = (
            (CardTransaction.Status.PLANNED, "Previsão"),
            (CardTransaction.Status.CONFIRMED, "Realizada"),
        )

    def clean(self):
        cleaned = super().clean()
        purchase_date = cleaned.get("purchase_date")
        status = cleaned.get("status")
        if self.instance.pk and self.instance.card_id:
            original_locked = CardInvoice.objects.filter(
                user=self.user,
                card_id=self.instance.card_id,
                is_cancelled=False,
                period_start__lte=self.instance.purchase_date,
                closing_date__gte=self.instance.purchase_date,
            ).exists()
            if original_locked:
                self.add_error("purchase_date", "Esta compra pertence a uma fatura fechada e não pode ser editada.")
        if purchase_date and self.instance._state.adding:
            # Na criação, mês futuro é previsão. Na edição, vale a situação
            # escolhida — senão "Realizada" em mês futuro não pegava. (O PK já
            # vem preenchido no objeto novo, por isso _state.adding.)
            today = timezone.localdate()
            if (purchase_date.year, purchase_date.month) > (today.year, today.month):
                cleaned["status"] = CardTransaction.Status.PLANNED
        card = cleaned.get("card")
        amount = cleaned.get("amount")
        if cleaned.get("status") == CardTransaction.Status.CONFIRMED and card is not None and card.credit_limit and amount:
            usage = _open_card_usage(
                self.user, card,
                exclude_transaction_pk=self.instance.pk if self.instance.pk else None,
            )
            if usage + amount > card.credit_limit:
                self.add_error(
                    "amount",
                    f"Esta compra ultrapassa o limite do cartão: já há {_brl_value(usage)} em compras "
                    f"ainda não pagas e esta compra é de {_brl_value(amount)} (limite de {_brl_value(card.credit_limit)}). "
                    "Registre uma compra menor ou pague a fatura antes.",
                )
        return cleaned


class CardPurchaseForm(forms.ModelForm):
    installment_count = forms.IntegerField(
        label="Quantidade de parcelas",
        min_value=1,
        max_value=48,
        initial=1,
        help_text="De 1 a 48. O total é dividido entre as faturas; eventual diferença de centavos fica nas primeiras parcelas.",
    )

    class Meta:
        model = CardPurchase
        fields = ("card", "purchase_date", "description", "category", "total_amount", "installment_count", "status")
        labels = {
            "card": "Cartão de crédito",
            "purchase_date": "Data da compra ou previsão",
            "description": "Descrição da compra",
            "category": "Categoria de despesa",
            "total_amount": "Valor total da compra",
            "status": "Situação",
        }
        help_texts = {
            "status": "Uma compra já realizada confirma todas as parcelas futuras desde o dia da compra.",
        }
        widgets = {
            "purchase_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "total_amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        self.fields["card"].queryset = PaymentCard.objects.filter(
            user=user, is_active=True, card_type=PaymentCard.CardType.CREDIT
        ).order_by("name")
        self.fields["category"].queryset = Category.objects.filter(
            user=user, is_active=True, kind=Category.Kind.EXPENSE
        ).order_by("name")
        self.fields["status"].choices = (
            (CardPurchase.Status.PLANNED, "Previsão"),
            (CardPurchase.Status.CONFIRMED, "Realizada"),
        )
        if self.instance.pk:
            self.fields["card"].queryset = PaymentCard.objects.filter(user=user).filter(
                Q(is_active=True, card_type=PaymentCard.CardType.CREDIT) | Q(pk=self.instance.card_id)
            )
            self.fields["category"].queryset = Category.objects.filter(user=user).filter(
                Q(is_active=True, kind=Category.Kind.EXPENSE) | Q(pk=self.instance.category_id)
            )

    def clean(self):
        cleaned = super().clean()
        purchase_date = cleaned.get("purchase_date")
        total_amount = cleaned.get("total_amount")
        installment_count = cleaned.get("installment_count")
        if total_amount is not None and installment_count and total_amount < Decimal(installment_count) / Decimal("100"):
            self.add_error("installment_count", "O valor total precisa cobrir pelo menos R$ 0,01 em cada parcela.")
        if purchase_date and self.instance._state.adding:
            # Na criação, mês futuro é previsão. Na edição, vale a situação
            # escolhida — senão "Realizada" em mês futuro não pegava. (O PK já
            # vem preenchido no objeto novo, por isso _state.adding.)
            if (purchase_date.year, purchase_date.month) > (timezone.localdate().year, timezone.localdate().month):
                cleaned["status"] = CardPurchase.Status.PLANNED
        card = cleaned.get("card")
        if (
            cleaned.get("status") == CardPurchase.Status.CONFIRMED
            and card is not None
            and card.credit_limit
            and total_amount
        ):
            usage = _open_card_usage(
                self.user, card,
                exclude_purchase_plan_pk=self.instance.pk if self.instance.pk else None,
            )
            if usage + total_amount > card.credit_limit:
                self.add_error(
                    "total_amount",
                    f"Esta compra ultrapassa o limite do cartão: já há {_brl_value(usage)} em compras "
                    f"ainda não pagas e esta compra é de {_brl_value(total_amount)} (limite de {_brl_value(card.credit_limit)}). "
                    "Registre uma compra menor ou pague a fatura antes.",
                )
        return cleaned


class PrepaidCardEntryForm(forms.ModelForm):
    class Meta:
        model = PrepaidCardEntry
        fields = ("card", "entry_type", "event_date", "description", "amount", "account", "category", "status")
        labels = {
            "card": "Cartão pré-pago",
            "entry_type": "Operação",
            "event_date": "Data",
            "description": "Descrição",
            "amount": "Valor",
            "account": "Conta bancária da recarga",
            "category": "Categoria da compra",
            "status": "Situação",
        }
        help_texts = {
            "entry_type": "Saldo inicial define o ponto de partida; crédito/recarga aumenta o saldo pré-pago; compra registra uma despesa no cartão.",
            "account": "Opcional no crédito/recarga. Selecione uma conta se o dinheiro saiu dela; deixe vazio para crédito externo, como benefício de alimentação.",
            "category": "Preencha somente para uma compra. A compra entra no realizado e no orçamento.",
            "status": "Recargas e compras futuras ficam como previsão; quando ocorrerem, edite para Realizada.",
        }
        widgets = {
            "event_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        cards = PaymentCard.objects.filter(user=user, is_active=True, card_type=PaymentCard.CardType.PREPAID)
        accounts = FinancialAccount.objects.filter(user=user, is_active=True).exclude(account_type=FinancialAccount.AccountType.PREPAID)
        categories = Category.objects.filter(user=user, is_active=True, kind=Category.Kind.EXPENSE)
        if self.instance.pk:
            cards = PaymentCard.objects.filter(user=user).filter(Q(is_active=True, card_type=PaymentCard.CardType.PREPAID) | Q(pk=self.instance.card_id))
            accounts = FinancialAccount.objects.filter(user=user).exclude(account_type=FinancialAccount.AccountType.PREPAID).filter(Q(is_active=True) | Q(pk=self.instance.account_id))
            categories = Category.objects.filter(user=user).filter(Q(is_active=True, kind=Category.Kind.EXPENSE) | Q(pk=self.instance.category_id))
        self.fields["card"].queryset = cards.order_by("name")
        self.fields["account"].queryset = accounts.order_by("name")
        self.fields["category"].queryset = categories.order_by("name")
        self.fields["account"].required = False
        self.fields["category"].required = False
        self.fields["status"].choices = (
            (PrepaidCardEntry.Status.PLANNED, "Previsão"),
            (PrepaidCardEntry.Status.CONFIRMED, "Realizada"),
        )

    def clean(self):
        cleaned = super().clean()
        entry_type = cleaned.get("entry_type")
        event_date = cleaned.get("event_date")
        if entry_type == PrepaidCardEntry.EntryType.OPENING:
            cleaned["status"] = PrepaidCardEntry.Status.CONFIRMED
            if cleaned.get("event_date") and cleaned["event_date"] > timezone.localdate():
                self.add_error("event_date", "A data do saldo inicial não pode estar no futuro.")
            if cleaned.get("account"):
                self.add_error("account", "Saldo inicial não usa conta bancária.")
            if cleaned.get("category"):
                self.add_error("category", "Saldo inicial não usa categoria.")
        elif event_date:
            today = timezone.localdate()
            if self.instance._state.adding and (event_date.year, event_date.month) > (today.year, today.month):
                cleaned["status"] = PrepaidCardEntry.Status.PLANNED
            elif not self.instance.pk and not cleaned.get("status"):
                cleaned["status"] = PrepaidCardEntry.Status.CONFIRMED
        if (
            entry_type == PrepaidCardEntry.EntryType.PURCHASE
            and cleaned.get("status") == PrepaidCardEntry.Status.CONFIRMED
            and cleaned.get("card") is not None
            and cleaned.get("amount")
            and event_date
        ):
            from .card_services import prepaid_card_balance

            balance = prepaid_card_balance(
                cleaned["card"], as_of=event_date,
                exclude_pk=self.instance.pk if self.instance.pk else None,
            )
            if cleaned["amount"] > balance:
                self.add_error(
                    "amount",
                    f"Esta compra de {_brl_value(cleaned['amount'])} ultrapassa o saldo do cartão "
                    f"na data ({_brl_value(balance)}). Registre uma recarga antes ou ajuste o valor.",
                )
        return cleaned


class CsvImportUploadForm(forms.Form):
    account = forms.ModelChoiceField(queryset=FinancialAccount.objects.none(), label="Conta do extrato")
    file = forms.FileField(label="Arquivo CSV ou OFX")
    delimiter = forms.ChoiceField(
        label="Separador de colunas",
        choices=(("auto", "Detectar automaticamente"), (";", "Ponto e vírgula (;)"), (",", "Vírgula (,)"), ("\t", "Tabulação")),
        initial="auto",
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account"].queryset = FinancialAccount.objects.filter(
            user=user, is_active=True
        ).exclude(account_type=FinancialAccount.AccountType.PREPAID).order_by("name")
        self.fields["delimiter"].help_text = "Aplicado apenas a CSV. Arquivos OFX/QFX são reconhecidos automaticamente."

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if not uploaded.name.lower().endswith((".csv", ".ofx", ".qfx")):
            raise forms.ValidationError("Selecione um extrato .csv, .ofx ou .qfx.")
        if uploaded.size > 1_000_000:
            raise forms.ValidationError("O arquivo deve ter até 1 MB nesta primeira versão.")
        return uploaded


class CsvImportMappingForm(forms.Form):
    date_column = forms.ChoiceField(label="Coluna de data")
    description_column = forms.ChoiceField(label="Coluna de descrição")
    amount_column = forms.ChoiceField(label="Coluna de valor")
    reference_column = forms.ChoiceField(label="Identificador único (opcional)", required=False)
    date_format = forms.ChoiceField(
        label="Formato de data",
        choices=(("auto", "Detectar formatos comuns"), ("dmy", "Dia/mês/ano"), ("ymd", "Ano-mês-dia"), ("mdy", "Mês/dia/ano")),
        initial="auto",
    )
    amount_mode = forms.ChoiceField(
        label="Como identificar receita e despesa",
        choices=(
            ("negative_expense", "Valor negativo = despesa; positivo = receita"),
            ("positive_expense", "Valor positivo = despesa; negativo = receita"),
            ("all_expense", "Todas as linhas são despesas"),
            ("all_income", "Todas as linhas são receitas"),
        ),
        initial="negative_expense",
    )
    default_category = forms.ModelChoiceField(queryset=Category.objects.none(), label="Categoria padrão (opcional)", required=False)
    target_card = forms.ModelChoiceField(queryset=PaymentCard.objects.none(), label="Cartão de destino (somente OFX de fatura de cartão)", required=False)

    def __init__(self, *args, user, batch, **kwargs):
        super().__init__(*args, **kwargs)
        self.batch = batch
        options = [(header, header) for header in batch.headers]
        blank_choice = [("", "— selecione —")]
        for name in ("date_column", "description_column", "amount_column"):
            self.fields[name].choices = blank_choice + options
        self.fields["reference_column"].choices = blank_choice + options
        self.fields["reference_column"].help_text = "Se o extrato tiver um ID estável por transação, mapeie-o para melhorar a detecção de reimportações. O app armazena apenas um hash do identificador."
        self.fields["default_category"].queryset = Category.objects.filter(user=user, is_active=True).order_by("kind", "name")
        self.fields["default_category"].label_from_instance = lambda category: f"{category.get_kind_display()} · {category.name}"
        is_card_batch = (
            batch.file_format == CsvImportBatch.FileFormat.OFX
            and bool(batch.rows)
            and batch.rows[0].get("_kind") == "credit_card"
        )
        if is_card_batch:
            self.fields["target_card"].queryset = PaymentCard.objects.filter(
                user=user, is_active=True, card_type=PaymentCard.CardType.CREDIT
            ).order_by("name")
        else:
            del self.fields["target_card"]
        if batch.mapping:
            saved_mapping = dict(batch.mapping)
            category_id = saved_mapping.pop("default_category_id", "")
            card_id = saved_mapping.pop("target_card_id", "")
            self.initial.update(saved_mapping)
            if category_id:
                self.initial["default_category"] = category_id
            if card_id and is_card_batch:
                self.initial["target_card"] = card_id
        else:
            def normalized_header(value):
                decomposed = unicodedata.normalize("NFKD", value.casefold())
                return "".join(character for character in decomposed if not unicodedata.combining(character)).strip()

            aliases = {
                "date_column": {"data", "date", "data da transacao", "data transacao", "dtposted"},
                "description_column": {"descricao", "description", "historico", "lancamento", "title", "memo", "name"},
                "amount_column": {"valor", "amount", "value", "trnamt"},
                "reference_column": {"identificador", "id", "reference", "transaction id", "id da transacao", "fitid"},
            }
            normalized_options = [(normalized_header(header), header) for header in batch.headers]
            for field_name, field_aliases in aliases.items():
                matches = [header for normalized, header in normalized_options if normalized in field_aliases]
                if len(matches) == 1:
                    self.initial[field_name] = matches[0]

    def clean(self):
        cleaned = super().clean()
        chosen = [cleaned.get(name) for name in ("date_column", "description_column", "amount_column")]
        if all(chosen) and len(set(chosen)) != len(chosen):
            raise forms.ValidationError("Escolha uma coluna diferente para data, descrição e valor.")
        reference_column = cleaned.get("reference_column")
        if reference_column and reference_column in chosen:
            self.add_error("reference_column", "O identificador precisa estar em uma coluna própria.")
        category = cleaned.get("default_category")
        cleaned["default_category_id"] = str(category.pk) if category else ""
        cleaned.pop("default_category", None)
        target_card = cleaned.get("target_card")
        cleaned["target_card_id"] = str(target_card.pk) if target_card else ""
        cleaned.pop("target_card", None)
        return cleaned


class CsvImportCategoryRuleForm(forms.ModelForm):
    class Meta:
        model = CsvImportCategoryRule
        fields = ("description_key", "kind", "category")
        labels = {
            "description_key": "Descrição identificada no extrato",
            "kind": "Tipo",
            "category": "Categoria detalhada",
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["category"].queryset = Category.objects.filter(user=user).order_by("kind", "name")
        self.fields["category"].label_from_instance = self._category_label
        self.fields["description_key"].help_text = "A regra vale para a mesma descrição normalizada e o mesmo tipo de movimento."

    @staticmethod
    def _category_label(category):
        return f"{category.parent.name} › {category.name}" if category.parent_id else category.name

    def clean_description_key(self):
        value = " ".join(unicodedata.normalize("NFKD", self.cleaned_data["description_key"].casefold()).split())
        value = "".join(character for character in value if not unicodedata.combining(character))
        if not value:
            raise forms.ValidationError("Informe uma descrição.")
        return value[:240]

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get("category")
        kind = cleaned.get("kind")
        description_key = cleaned.get("description_key")
        if category and kind and category.kind != kind:
            self.add_error("category", "A categoria precisa ter o mesmo tipo da regra.")
        if kind and description_key:
            duplicates = CsvImportCategoryRule.objects.filter(user=self.user, kind=kind, description_key=description_key)
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                self.add_error("description_key", "Já existe uma regra para essa descrição e tipo.")
        return cleaned

    def save(self, commit=True):
        self.instance.user = self.user
        return super().save(commit=commit)


class FinancialGoalForm(forms.ModelForm):
    class Meta:
        model = FinancialGoal
        fields = ("name", "reserve_account", "target_amount", "initial_saved", "target_date", "note")
        labels = {
            "name": "Nome do objetivo",
            "reserve_account": "Conta da caixinha (destino dos aportes)",
            "target_amount": "Valor-alvo",
            "initial_saved": "Valor que já está reservado",
            "target_date": "Prazo (opcional)",
            "note": "Observação (opcional)",
        }
        widgets = {
            "target_amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "initial_saved": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "target_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        self.fields["reserve_account"].queryset = FinancialAccount.objects.filter(
            user=user
        ).filter(Q(is_active=True) | Q(pk=self.instance.reserve_account_id)).exclude(
            account_type=FinancialAccount.AccountType.PREPAID
        ).order_by("name")
        self.fields["initial_saved"].help_text = "Saldo já guardado antes de começar a registrar aportes no app."

    def clean(self):
        cleaned = super().clean()
        name = cleaned.get("name")
        if name:
            existing = FinancialGoal.objects.filter(user=self.user, name__iexact=name)
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error("name", "Já existe um objetivo com este nome.")
        return cleaned


class GoalContributionForm(forms.ModelForm):
    class Meta:
        model = GoalContribution
        fields = ("date", "direction", "amount", "source_account", "status", "note")
        labels = {
            "date": "Data",
            "direction": "Movimento",
            "amount": "Valor do aporte",
            "source_account": "Outra conta da transferência",
            "status": "Situação",
            "note": "Observação (opcional)",
        }
        widgets = {
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
        }

    def __init__(self, *args, user, goal, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.goal = goal
        self.instance.user = user
        self.instance.goal = goal
        self.fields["source_account"].queryset = FinancialAccount.objects.filter(
            user=user
        ).filter(Q(is_active=True) | Q(pk=self.instance.source_account_id)).exclude(
            account_type=FinancialAccount.AccountType.PREPAID
        ).exclude(pk=goal.reserve_account_id).order_by("name")
        self.fields["status"].choices = [
            (GoalContribution.Status.PLANNED, GoalContribution.Status.PLANNED.label),
            (GoalContribution.Status.CONFIRMED, GoalContribution.Status.CONFIRMED.label),
        ]
        self.fields["status"].help_text = "Aporte realizado transfere o saldo agora; aporte planejado entra na projeção da conta."
        self.fields["direction"].help_text = "Retiradas reduzem o progresso da meta e transferem o valor da caixinha para a outra conta."

    def clean(self):
        cleaned = super().clean()
        event_date = cleaned.get("date")
        status = cleaned.get("status")
        today = timezone.localdate()
        if event_date and status == GoalContribution.Status.CONFIRMED and event_date > today:
            self.add_error("status", "Um aporte com data futura deve ficar como planejado.")
        if event_date and status == GoalContribution.Status.PLANNED and event_date < today:
            self.add_error("status", "Para data passada, registre o aporte como realizado.")
        direction = cleaned.get("direction")
        amount = cleaned.get("amount")
        if event_date and amount and direction and status:
            entries = list(self.goal.contributions.filter(user=self.user).exclude(
                status=GoalContribution.Status.CANCELLED
            ).exclude(pk=self.instance.pk).values("date", "amount", "direction"))
            entries.append({"date": event_date, "amount": amount, "direction": direction})
            balance = self.goal.initial_saved
            entries_by_date = {}
            for entry in entries:
                day = entries_by_date.setdefault(entry["date"], {"deposits": Decimal("0.00"), "withdrawals": Decimal("0.00")})
                key = "deposits" if entry["direction"] == GoalContribution.Direction.DEPOSIT else "withdrawals"
                day[key] += entry["amount"]
            invalid_withdrawal = False
            for day in sorted(entries_by_date):
                balance += entries_by_date[day]["deposits"]
                balance -= entries_by_date[day]["withdrawals"]
                if balance < 0:
                    invalid_withdrawal = True
                    break
            if invalid_withdrawal:
                self.add_error("amount", "Esta alteração deixaria a caixinha com saldo negativo em uma das datas registradas.")
        return cleaned


class DebtForm(forms.ModelForm):
    class Meta:
        model = Debt
        fields = (
            "name", "creditor", "original_amount", "current_balance",
            "monthly_payment", "remaining_installments", "monthly_interest_rate",
            "payoff_quote", "quote_remaining_installments",
            "next_due_date", "note",
        )
        labels = {
            "name": "Nome da dívida",
            "creditor": "Credor",
            "original_amount": "Valor contratado (opcional)",
            "current_balance": "Saldo atual informado",
            "monthly_payment": "Valor da parcela (opcional)",
            "remaining_installments": "Parcelas restantes (opcional)",
            "monthly_interest_rate": "Taxa mensal em % (opcional)",
            "payoff_quote": "Cotação do credor para quitação (opcional)",
            "quote_remaining_installments": "Parcelas consideradas na cotação",
            "next_due_date": "Próximo vencimento (opcional)",
            "note": "Observações (opcional)",
        }
        widgets = {
            "original_amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "current_balance": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "monthly_payment": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "monthly_interest_rate": forms.NumberInput(attrs={"step": "0.0001", "inputmode": "decimal"}),
            "payoff_quote": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "next_due_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.instance.user = user
        self.fields["original_amount"].required = False
        self.fields["monthly_payment"].required = False
        self.fields["remaining_installments"].required = False
        self.fields["monthly_interest_rate"].required = False
        self.fields["payoff_quote"].required = False
        self.fields["quote_remaining_installments"].required = False
        self.fields["next_due_date"].required = False
        self.fields["monthly_interest_rate"].help_text = "Use a taxa mensal do demonstrativo se não tiver uma cotação de quitação. Se preencher a cotação e as parcelas consideradas, o app estima a taxa implícita e usa essa taxa na projeção."
        self.fields["payoff_quote"].help_text = "Valor oferecido pelo credor para quitar agora. Informe também quantas parcelas a cotação considera."
        self.fields["quote_remaining_installments"].help_text = "Use o número de parcelas em aberto considerado pelo credor na cotação."
        self.fields["current_balance"].help_text = "Saldo informado por você. Atualize após conferir o extrato/ demonstrativo do credor."

    def clean(self):
        cleaned = super().clean()
        quote = cleaned.get("payoff_quote")
        quote_installments = cleaned.get("quote_remaining_installments")
        if bool(quote) != bool(quote_installments):
            self.add_error("payoff_quote", "Para estimar a taxa, preencha a cotação e a quantidade de parcelas considerada.")
        if quote and not cleaned.get("monthly_payment"):
            self.add_error("monthly_payment", "Informe o valor da parcela para calcular a taxa implícita da cotação.")
        name = cleaned.get("name")
        if name:
            existing = Debt.objects.filter(user=self.user, name__iexact=name)
            if self.instance.pk:
                existing = existing.exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error("name", "Já existe uma dívida com este nome.")
        return cleaned


class DebtPaymentForm(forms.ModelForm):
    class Meta:
        model = DebtPayment
        fields = ("date", "amount", "account", "category", "status", "note")
        labels = {
            "date": "Data do pagamento/vencimento",
            "amount": "Valor pago ou previsto",
            "account": "Conta de saída",
            "category": "Categoria de despesa (opcional)",
            "status": "Situação",
            "note": "Observação (opcional)",
        }
        widgets = {
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "amount": forms.NumberInput(attrs={"step": "0.01", "inputmode": "decimal"}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user, debt, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.debt = debt
        self.instance.user = user
        self.instance.debt = debt
        self.fields["account"].queryset = FinancialAccount.objects.filter(
            user=user
        ).filter(Q(is_active=True) | Q(pk=self.instance.account_id)).exclude(
            account_type=FinancialAccount.AccountType.PREPAID
        ).order_by("name")
        self.fields["category"].queryset = Category.objects.filter(
            user=user, kind=Category.Kind.EXPENSE
        ).filter(Q(is_active=True) | Q(pk=self.instance.category_id)).order_by("name")
        self.fields["category"].required = False
        self.fields["status"].choices = [
            (DebtPayment.Status.PLANNED, DebtPayment.Status.PLANNED.label),
            (DebtPayment.Status.CONFIRMED, DebtPayment.Status.CONFIRMED.label),
        ]
        self.fields["status"].help_text = "Realizada lança uma despesa no saldo e orçamento; planejada aparece na projeção."

    def clean(self):
        cleaned = super().clean()
        event_date = cleaned.get("date")
        status = cleaned.get("status")
        today = timezone.localdate()
        if event_date and status == DebtPayment.Status.CONFIRMED and event_date > today:
            self.add_error("status", "Um pagamento com data futura deve ficar como planejado.")
        if event_date and status == DebtPayment.Status.PLANNED and event_date < today:
            self.add_error("status", "Para data passada, registre o pagamento como realizado.")
        return cleaned


class CardInvoicePaymentForm(forms.ModelForm):
    class Meta:
        model = CardInvoicePayment
        fields = ("account", "paid_date")
        labels = {"account": "Conta de onde saiu o pagamento", "paid_date": "Data do pagamento"}
        widgets = {"paid_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}

    def __init__(self, *args, user, invoice, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.invoice = invoice
        self.instance.user = user
        self.instance.invoice = invoice
        self.fields["account"].queryset = FinancialAccount.objects.filter(user=user, is_active=True).order_by("name")
        if not self.instance.pk:
            self.fields["paid_date"].initial = timezone.localdate()
            self.fields["account"].initial = invoice.card.paying_account_id

    def clean_paid_date(self):
        paid_date = self.cleaned_data["paid_date"]
        if paid_date > timezone.localdate():
            raise forms.ValidationError("A data de pagamento não pode estar no futuro.")
        if paid_date < self.invoice.closing_date:
            raise forms.ValidationError("O pagamento não pode ser anterior ao fechamento da fatura.")
        return paid_date

    def clean(self):
        cleaned = super().clean()
        account = cleaned.get("account")
        paid_date = cleaned.get("paid_date")
        if not account or not paid_date:
            return cleaned

        candidates = FinancialMovement.objects.filter(
            user=self.user,
            account=account,
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status__in=[FinancialMovement.Status.CONFIRMED, FinancialMovement.Status.RECONCILED],
            source=FinancialMovement.Source.IMPORT,
            external_source="bank_csv",
            amount=self.invoice.amount,
            settlement_date=paid_date,
        )
        card_name = unicodedata.normalize("NFKD", self.invoice.card.name.casefold())
        card_name = "".join(character for character in card_name if not unicodedata.combining(character))
        keywords = ("fatura", "cartao", "pagto", "credit card")
        for movement in candidates:
            description = unicodedata.normalize("NFKD", (movement.description or "").casefold())
            description = "".join(character for character in description if not unicodedata.combining(character))
            if any(keyword in description for keyword in keywords) or (len(card_name) >= 4 and card_name in description):
                self.add_error(
                    "paid_date",
                    "Já existe uma saída do extrato com esta conta, data e valor. Cancele essa movimentação importada antes de registrar o pagamento da fatura, para não duplicar o saldo nem as despesas.",
                )
                break
        return cleaned
