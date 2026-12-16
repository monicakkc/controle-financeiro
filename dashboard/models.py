import uuid
from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q


class FinancialAccount(models.Model):
    class AccountType(models.TextChoices):
        BANK = "bank", "Conta corrente"
        INVESTMENT = "investment", "Conta de aplicação"
        CASH = "cash", "Dinheiro"
        PREPAID = "prepaid", "Cartão pré-pago"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="financial_accounts")
    name = models.CharField(max_length=100)
    account_type = models.CharField(max_length=16, choices=AccountType.choices)
    opening_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    opening_date = models.DateField()
    currency = models.CharField(max_length=3, default="BRL")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="uq_account_user_name"),
        ]

    def __str__(self):
        return self.name


class FinancialAccountAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        STATUS_CHANGED = "status_changed", "Situação alterada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="financial_account_audit_entries")
    account = models.ForeignKey(FinancialAccount, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=16, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["account", "created_at"], name="idx_account_audit_account_time"),
            models.Index(fields=["user", "created_at"], name="idx_account_audit_user_time"),
        ]


class Category(models.Model):
    class Kind(models.TextChoices):
        INCOME = "income", "Receita"
        EXPENSE = "expense", "Despesa"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="financial_categories")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "kind", "name"], name="uq_category_user_kind_name"),
        ]

    def clean(self):
        super().clean()
        if self.parent_id and self.user_id and self.parent.user_id != self.user_id:
            from django.core.exceptions import ValidationError

            raise ValidationError({"parent": "A categoria superior deve pertencer ao mesmo usuário."})
        if self.parent_id and self.parent.kind != self.kind:
            from django.core.exceptions import ValidationError

            raise ValidationError({"parent": "A categoria superior deve ter o mesmo tipo."})

    def __str__(self):
        return self.name


class MonthlyBudget(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="monthly_budgets")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="monthly_budgets")
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__kind", "category__name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "category", "year", "month"], name="uq_budget_user_category_month"),
            models.CheckConstraint(condition=Q(month__gte=1, month__lte=12), name="ck_budget_month_range"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_budget_amount_positive"),
        ]

    def clean(self):
        super().clean()
        if self.category_id and self.user_id and self.category.user_id != self.user_id:
            from django.core.exceptions import ValidationError

            raise ValidationError({"category": "A categoria deve pertencer ao mesmo usuário do orçamento."})

    def __str__(self):
        return f"{self.category.name} · {self.month:02d}/{self.year}"


class MonthlyBudgetRecurrence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budget_recurrences")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="budget_recurrences")
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    start_year = models.PositiveSmallIntegerField()
    start_month = models.PositiveSmallIntegerField()
    end_year = models.PositiveSmallIntegerField(null=True, blank=True)
    end_month = models.PositiveSmallIntegerField(null=True, blank=True)
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category__kind", "category__name", "start_year", "start_month"]
        constraints = [
            models.UniqueConstraint(fields=["user", "category", "start_year", "start_month"], name="uq_budget_recurrence_start"),
            models.CheckConstraint(condition=Q(start_month__gte=1, start_month__lte=12), name="ck_recurrence_start_month"),
            models.CheckConstraint(condition=Q(end_month__isnull=True) | Q(end_month__gte=1, end_month__lte=12), name="ck_recurrence_end_month"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_recurrence_amount_positive"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.category_id and self.user_id and self.category.user_id != self.user_id:
            errors["category"] = "A categoria deve pertencer ao mesmo usuário da recorrência."
        if bool(self.end_year) != bool(self.end_month):
            errors["end_month"] = "Informe mês e ano de término juntos, ou deixe os dois vazios."
        if self.end_year and self.end_month and self.start_year and self.start_month:
            if (self.end_year, self.end_month) < (self.start_year, self.start_month):
                errors["end_month"] = "O término não pode ser anterior ao início."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.category.name} · mensal desde {self.start_month:02d}/{self.start_year}"


class PaymentCard(models.Model):
    class CardType(models.TextChoices):
        CREDIT = "credit", "Crédito"
        PREPAID = "prepaid", "Pré-pago"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="payment_cards")
    name = models.CharField(max_length=100)
    card_type = models.CharField(max_length=12, choices=CardType.choices)
    credit_limit = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    closing_day = models.PositiveSmallIntegerField(null=True, blank=True)
    due_day = models.PositiveSmallIntegerField(null=True, blank=True)
    paying_account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, null=True, blank=True, related_name="payment_cards")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="uq_card_user_name"),
            models.CheckConstraint(condition=Q(credit_limit__isnull=True) | Q(credit_limit__gt=0), name="ck_card_limit_positive"),
            models.CheckConstraint(condition=Q(closing_day__isnull=True) | Q(closing_day__gte=1, closing_day__lte=31), name="ck_card_closing_day"),
            models.CheckConstraint(condition=Q(due_day__isnull=True) | Q(due_day__gte=1, due_day__lte=31), name="ck_card_due_day"),
            models.CheckConstraint(
                condition=(
                    Q(card_type="credit", closing_day__isnull=False, due_day__isnull=False, paying_account__isnull=False)
                    | Q(card_type="prepaid", closing_day__isnull=True, due_day__isnull=True, paying_account__isnull=True, credit_limit__isnull=True)
                ),
                name="ck_card_type_configuration",
            ),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.card_type == self.CardType.CREDIT:
            if not self.closing_day:
                errors["closing_day"] = "Informe o dia de fechamento do cartão de crédito."
            if not self.due_day:
                errors["due_day"] = "Informe o dia de vencimento da fatura."
            if not self.paying_account_id:
                errors["paying_account"] = "Selecione a conta que paga a fatura."
        elif self.card_type == self.CardType.PREPAID and any((self.credit_limit, self.closing_day, self.due_day, self.paying_account_id)):
            errors["card_type"] = "Cartão pré-pago não usa limite, fechamento, vencimento ou conta pagadora."
        if self.paying_account_id and self.user_id and self.paying_account.user_id != self.user_id:
            errors["paying_account"] = "A conta pagadora deve pertencer ao mesmo usuário."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.name


class CardPurchase(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Previsão"
        CONFIRMED = "confirmed", "Realizada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_purchases")
    card = models.ForeignKey(PaymentCard, on_delete=models.PROTECT, related_name="purchases")
    category = models.ForeignKey("Category", on_delete=models.PROTECT, related_name="card_purchases")
    description = models.CharField(max_length=240)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    purchase_date = models.DateField()
    installment_count = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=12, choices=Status.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-purchase_date", "description"]
        constraints = [
            models.CheckConstraint(condition=Q(total_amount__gt=0), name="ck_cardpurchase_amount_positive"),
            models.CheckConstraint(condition=Q(installment_count__gte=1, installment_count__lte=48), name="ck_cardpurchase_installments_range"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.card_id and self.user_id:
            if self.card.user_id != self.user_id:
                errors["card"] = "O cartão deve pertencer ao mesmo usuário."
            elif self.card.card_type != PaymentCard.CardType.CREDIT:
                errors["card"] = "Parcelamentos estão disponíveis apenas para cartões de crédito."
        if self.category_id and self.user_id:
            if self.category.user_id != self.user_id:
                errors["category"] = "A categoria deve pertencer ao mesmo usuário."
            elif self.category.kind != Category.Kind.EXPENSE:
                errors["category"] = "Escolha uma categoria de despesa."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        suffix = f" · {self.installment_count}x" if self.installment_count > 1 else ""
        return f"{self.description}{suffix} · {self.purchase_date:%d/%m/%Y}"


class CardTransaction(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Previsão"
        CONFIRMED = "confirmed", "Realizada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_transactions")
    purchase_plan = models.ForeignKey("CardPurchase", on_delete=models.PROTECT, null=True, blank=True, related_name="installments")
    card = models.ForeignKey(PaymentCard, on_delete=models.PROTECT, related_name="transactions")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="card_transactions")
    description = models.CharField(max_length=240)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    purchase_date = models.DateField()
    installment_number = models.PositiveSmallIntegerField(default=1)
    installment_count = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=12, choices=Status.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-purchase_date", "description"]
        indexes = [
            models.Index(fields=["user", "purchase_date", "status"], name="idx_cardtx_user_date_state"),
            models.Index(fields=["user", "category", "purchase_date"], name="idx_cardtx_user_cat_date"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_cardtx_amount_positive"),
            models.CheckConstraint(condition=Q(installment_number__gte=1) & Q(installment_number__lte=F("installment_count")), name="ck_cardtx_installment_order"),
            models.CheckConstraint(condition=Q(installment_count__gte=1, installment_count__lte=48), name="ck_cardtx_installment_count"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.card_id and self.user_id:
            if self.card.user_id != self.user_id:
                errors["card"] = "O cartão deve pertencer ao mesmo usuário."
            elif self.card.card_type != PaymentCard.CardType.CREDIT:
                errors["card"] = "Nesta etapa, lançamentos estão disponíveis apenas para cartões de crédito."
        if self.purchase_plan_id and self.user_id and self.purchase_plan.user_id != self.user_id:
            errors["purchase_plan"] = "A compra parcelada deve pertencer ao mesmo usuário."
        if self.category_id and self.user_id:
            if self.category.user_id != self.user_id:
                errors["category"] = "A categoria deve pertencer ao mesmo usuário."
            elif self.category.kind != Category.Kind.EXPENSE:
                errors["category"] = "Escolha uma categoria de despesa."
        if self.user_id and self.card_id and self.purchase_date and CardInvoice.objects.filter(
            user_id=self.user_id,
            card_id=self.card_id,
            is_cancelled=False,
            period_start__lte=self.purchase_date,
            closing_date__gte=self.purchase_date,
        ).exists():
            errors["purchase_date"] = "Esta compra pertence a uma fatura fechada e não pode ser alterada."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.description} · {self.purchase_date:%d/%m/%Y}"


class CardTransactionAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_transaction_audit_entries")
    transaction = models.ForeignKey(CardTransaction, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["transaction", "created_at"], name="idx_cardtx_audit_created"),
            models.Index(fields=["user", "created_at"], name="idx_cardtx_audit_user_time"),
        ]


class CardPurchaseAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_purchase_audit_entries")
    purchase = models.ForeignKey(CardPurchase, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["purchase", "created_at"], name="idx_cardpurchase_audit_created"),
            models.Index(fields=["user", "created_at"], name="idx_cardpur_audit_user_time"),
        ]


class PrepaidCardEntry(models.Model):
    class EntryType(models.TextChoices):
        OPENING = "opening", "Saldo inicial"
        LOAD = "load", "Crédito / recarga"
        PURCHASE = "purchase", "Compra"

    class Status(models.TextChoices):
        PLANNED = "planned", "Previsão"
        CONFIRMED = "confirmed", "Realizada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="prepaid_card_entries")
    card = models.ForeignKey(PaymentCard, on_delete=models.PROTECT, related_name="prepaid_entries")
    entry_type = models.CharField(max_length=12, choices=EntryType.choices)
    description = models.CharField(max_length=240)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    event_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices)
    account = models.ForeignKey(FinancialAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="prepaid_card_loads")
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="prepaid_card_purchases")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-event_date", "description"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_prepaid_entry_amount_positive"),
        ]
        indexes = [
            models.Index(fields=["user", "event_date", "status"], name="idx_prepaid_user_date_state"),
            models.Index(fields=["user", "card", "event_date"], name="idx_prepaid_user_card_date"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.card_id and self.user_id:
            if self.card.user_id != self.user_id:
                errors["card"] = "O cartão deve pertencer ao mesmo usuário."
            elif self.card.card_type != PaymentCard.CardType.PREPAID:
                errors["card"] = "Escolha um cartão pré-pago."
        if self.account_id and self.user_id and self.account.user_id != self.user_id:
            errors["account"] = "A conta da recarga deve pertencer ao mesmo usuário."
        if self.entry_type == self.EntryType.LOAD and self.account_id and self.account.account_type == FinancialAccount.AccountType.PREPAID:
            errors["account"] = "Selecione uma conta bancária ou dinheiro para financiar a recarga."
        if self.category_id and self.user_id:
            if self.category.user_id != self.user_id:
                errors["category"] = "A categoria deve pertencer ao mesmo usuário."
            elif self.category.kind != Category.Kind.EXPENSE:
                errors["category"] = "Escolha uma categoria de despesa."
        if self.entry_type == self.EntryType.OPENING:
            if self.account_id or self.category_id:
                errors["entry_type"] = "Saldo inicial não usa conta bancária nem categoria."
            if self.status != self.Status.CONFIRMED:
                errors["status"] = "Saldo inicial deve ser realizado."
            if self.card_id and PrepaidCardEntry.objects.filter(card_id=self.card_id, entry_type=self.EntryType.OPENING, status__in=[self.Status.PLANNED, self.Status.CONFIRMED]).exclude(pk=self.pk).exists():
                errors["entry_type"] = "Este cartão já tem um saldo inicial ativo. Edite o registro existente."
        elif self.entry_type == self.EntryType.LOAD:
            if self.category_id:
                errors["category"] = "Crédito ou recarga não é despesa; deixe a categoria vazia."
        elif self.entry_type == self.EntryType.PURCHASE:
            if not self.category_id:
                errors["category"] = "Selecione uma categoria para a compra."
            if self.account_id:
                errors["account"] = "Compra pré-paga não debita a conta bancária; deixe-a vazia."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.get_entry_type_display()} · {self.description} · {self.event_date:%d/%m/%Y}"


class PrepaidCardEntryAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="prepaid_entry_audit_entries")
    entry = models.ForeignKey(PrepaidCardEntry, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["entry", "created_at"], name="idx_prepaid_audit_entry_time"),
            models.Index(fields=["user", "created_at"], name="idx_prepaid_audit_user_time"),
        ]


class CsvImportBatch(models.Model):
    class FileFormat(models.TextChoices):
        CSV = "csv", "CSV"
        OFX = "ofx", "OFX"

    class Status(models.TextChoices):
        UPLOADED = "uploaded", "Aguardando mapeamento"
        MAPPED = "mapped", "Pronta para revisão"
        IMPORTED = "imported", "Importada"
        UNDONE = "undone", "Desfeita"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="csv_import_batches")
    account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="csv_import_batches")
    file_name = models.CharField(max_length=255)
    file_format = models.CharField(max_length=4, choices=FileFormat.choices, default=FileFormat.CSV)
    delimiter = models.CharField(max_length=1, blank=True)
    header_row_number = models.PositiveIntegerField(default=1)
    headers = models.JSONField(default=list)
    rows = models.JSONField(default=list)
    mapping = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.UPLOADED)
    row_count = models.PositiveIntegerField(default=0)
    imported_count = models.PositiveIntegerField(default=0)
    duplicate_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    imported_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.file_name} · {self.account.name}"


class CsvImportCategoryRule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="csv_import_category_rules")
    kind = models.CharField(max_length=12, choices=Category.Kind.choices)
    description_key = models.CharField(max_length=240)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="csv_import_rules")
    use_count = models.PositiveIntegerField(default=0)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind", "description_key"]
        constraints = [
            models.UniqueConstraint(fields=["user", "kind", "description_key"], name="uq_csvcat_user_kind_desc"),
        ]
        indexes = [
            models.Index(fields=["user", "kind"], name="idx_csvcat_user_kind"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        if self.category_id and self.user_id and self.category.user_id != self.user_id:
            raise ValidationError({"category": "A categoria deve pertencer ao mesmo usuário da regra."})
        if self.category_id and self.kind and self.category.kind != self.kind:
            raise ValidationError({"category": "A categoria escolhida precisa ser do mesmo tipo da regra."})

    def __str__(self):
        return f"{self.description_key} → {self.category}"


class FinancialGoal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="financial_goals")
    name = models.CharField(max_length=120)
    reserve_account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="financial_goals")
    target_amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    initial_saved = models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(Decimal("0"))])
    target_date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=240, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["is_active", "target_date", "name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="uq_goal_user_name"),
            models.CheckConstraint(condition=Q(target_amount__gt=0), name="ck_goal_target_positive"),
            models.CheckConstraint(condition=Q(initial_saved__gte=0), name="ck_goal_initial_nonnegative"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        if self.reserve_account_id and self.user_id and self.reserve_account.user_id != self.user_id:
            raise ValidationError({"reserve_account": "A conta da caixinha deve pertencer ao mesmo usuário."})

    def __str__(self):
        return self.name


class GoalContribution(models.Model):
    class Direction(models.TextChoices):
        DEPOSIT = "deposit", "Aporte"
        WITHDRAWAL = "withdrawal", "Retirada"

    class Status(models.TextChoices):
        PLANNED = "planned", "Planejada"
        CONFIRMED = "confirmed", "Realizada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="goal_contributions")
    goal = models.ForeignKey(FinancialGoal, on_delete=models.PROTECT, related_name="contributions")
    source_account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="goal_contributions_out")
    movement = models.OneToOneField("FinancialMovement", null=True, blank=True, on_delete=models.PROTECT, related_name="goal_contribution")
    date = models.DateField()
    direction = models.CharField(max_length=12, choices=Direction.choices, default=Direction.DEPOSIT)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED)
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="ck_goal_contrib_positive")]
        indexes = [models.Index(fields=["user", "date"], name="idx_goal_contrib_user_date")]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        if self.goal_id and self.user_id and self.goal.user_id != self.user_id:
            raise ValidationError({"goal": "A meta deve pertencer ao mesmo usuário da contribuição."})
        if self.source_account_id and self.user_id and self.source_account.user_id != self.user_id:
            raise ValidationError({"source_account": "A conta de origem deve pertencer ao mesmo usuário."})
        if self.goal_id and self.source_account_id and self.goal.reserve_account_id == self.source_account_id:
            raise ValidationError({"source_account": "Escolha uma conta diferente da caixinha da meta."})
        if self.movement_id and self.user_id and self.movement.user_id != self.user_id:
            raise ValidationError({"movement": "A movimentação deve pertencer ao mesmo usuário."})

    def __str__(self):
        return f"{self.goal.name} · {self.amount}"


class GoalContributionAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criado"
        UPDATED = "updated", "Alterado"
        CANCELLED = "cancelled", "Cancelado"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="goal_contribution_audit_entries")
    contribution = models.ForeignKey(GoalContribution, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["contribution", "created_at"], name="idx_goal_audit_goal_time")]


class Debt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="debts")
    name = models.CharField(max_length=120)
    creditor = models.CharField(max_length=120)
    original_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    current_balance = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0"))])
    monthly_payment = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    remaining_installments = models.PositiveSmallIntegerField(null=True, blank=True)
    monthly_interest_rate = models.DecimalField(max_digits=7, decimal_places=4, null=True, blank=True, validators=[MinValueValidator(Decimal("0"))])
    payoff_quote = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal("0.01"))])
    quote_remaining_installments = models.PositiveSmallIntegerField(null=True, blank=True)
    next_due_date = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=500, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["is_active", "next_due_date", "name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="uq_debt_user_name"),
            models.CheckConstraint(condition=Q(current_balance__gte=0), name="ck_debt_balance_nonnegative"),
            models.CheckConstraint(condition=Q(original_amount__isnull=True) | Q(original_amount__gt=0), name="ck_debt_original_positive"),
            models.CheckConstraint(condition=Q(monthly_payment__isnull=True) | Q(monthly_payment__gt=0), name="ck_debt_payment_positive"),
            models.CheckConstraint(condition=Q(remaining_installments__isnull=True) | Q(remaining_installments__gt=0), name="ck_debt_installments_positive"),
            models.CheckConstraint(condition=Q(monthly_interest_rate__isnull=True) | Q(monthly_interest_rate__gte=0), name="ck_debt_rate_nonnegative"),
            models.CheckConstraint(condition=Q(payoff_quote__isnull=True) | Q(payoff_quote__gt=0), name="ck_debt_quote_positive"),
            models.CheckConstraint(
                condition=(Q(payoff_quote__isnull=True, quote_remaining_installments__isnull=True) | Q(payoff_quote__isnull=False, quote_remaining_installments__gt=0)),
                name="ck_debt_quote_pair",
            ),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        if (self.payoff_quote is None) != (self.quote_remaining_installments is None):
            raise ValidationError({"payoff_quote": "Informe a cotação de quitação e as parcelas consideradas juntas."})

    def __str__(self):
        return f"{self.name} · {self.creditor}"


class DebtAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        STATUS_CHANGED = "status_changed", "Situação alterada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="debt_audit_entries")
    debt = models.ForeignKey(Debt, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=16, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["debt", "created_at"], name="idx_debt_audit_debt_time")]


class DebtPayment(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planejada"
        CONFIRMED = "confirmed", "Realizada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="debt_payments")
    debt = models.ForeignKey(Debt, on_delete=models.PROTECT, related_name="payments")
    account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="debt_payments")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, null=True, blank=True, related_name="debt_payments")
    movement = models.OneToOneField("FinancialMovement", on_delete=models.PROTECT, null=True, blank=True, related_name="debt_payment")
    date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED)
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="ck_debtpay_amount_positive")]
        indexes = [models.Index(fields=["user", "date"], name="idx_debt_payment_user_date")]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        if self.debt_id and self.user_id and self.debt.user_id != self.user_id:
            raise ValidationError({"debt": "A dívida deve pertencer ao mesmo usuário do pagamento."})
        if self.account_id and self.user_id and self.account.user_id != self.user_id:
            raise ValidationError({"account": "A conta deve pertencer ao mesmo usuário."})
        if self.account_id and self.account.account_type == FinancialAccount.AccountType.PREPAID:
            raise ValidationError({"account": "Pagamentos de dívida saem de uma conta bancária ou de dinheiro."})
        if self.category_id and self.user_id and self.category.user_id != self.user_id:
            raise ValidationError({"category": "A categoria deve pertencer ao mesmo usuário."})
        if self.category_id and self.category.kind != Category.Kind.EXPENSE:
            raise ValidationError({"category": "A categoria do pagamento deve ser de despesa."})
        if self.movement_id and self.user_id and self.movement.user_id != self.user_id:
            raise ValidationError({"movement": "A movimentação deve pertencer ao mesmo usuário."})


class DebtPaymentAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criado"
        UPDATED = "updated", "Alterado"
        CANCELLED = "cancelled", "Cancelado"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="debt_payment_audit_entries")
    payment = models.ForeignKey(DebtPayment, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["payment", "created_at"], name="idx_debtpay_audit_pay_time")]


class CardInvoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_invoices")
    card = models.ForeignKey(PaymentCard, on_delete=models.PROTECT, related_name="invoices")
    period_start = models.DateField()
    closing_date = models.DateField()
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    revision = models.PositiveSmallIntegerField(default=1)
    is_cancelled = models.BooleanField(default=False)
    closed_at = models.DateTimeField(auto_now_add=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-due_date", "card__name"]
        constraints = [
            models.UniqueConstraint(fields=["user", "card", "closing_date", "revision"], name="uq_invoice_card_close_rev"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_invoice_amount_positive"),
            models.CheckConstraint(condition=Q(period_start__lte=F("closing_date")), name="ck_invoice_period_order"),
        ]
        indexes = [
            models.Index(fields=["user", "due_date"], name="idx_invoice_user_due"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        if self.card_id and self.user_id:
            if self.card.user_id != self.user_id:
                raise ValidationError({"card": "O cartão deve pertencer ao mesmo usuário da fatura."})
            if self.card.card_type != PaymentCard.CardType.CREDIT:
                raise ValidationError({"card": "Apenas cartões de crédito possuem fatura nesta etapa."})


class CardInvoiceLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(CardInvoice, on_delete=models.CASCADE, related_name="lines")
    transaction = models.ForeignKey(CardTransaction, on_delete=models.PROTECT, related_name="invoice_lines")
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    description_snapshot = models.CharField(max_length=240)
    category_snapshot = models.CharField(max_length=100)
    purchase_date_snapshot = models.DateField()
    status_snapshot = models.CharField(max_length=12, default="confirmed")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_invoice_line_amount_positive"),
            models.UniqueConstraint(fields=["invoice", "transaction"], name="uq_invoice_line_transaction"),
        ]


class CardInvoicePayment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_invoice_payments")
    invoice = models.OneToOneField(CardInvoice, on_delete=models.PROTECT, related_name="payment")
    account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="card_invoice_payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    paid_date = models.DateField()
    is_cancelled = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-paid_date"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_invoice_payment_amount_positive"),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.invoice_id and self.user_id and self.invoice.user_id != self.user_id:
            errors["invoice"] = "A fatura deve pertencer ao mesmo usuário do pagamento."
        if self.invoice_id and self.invoice.is_cancelled:
            errors["invoice"] = "Não é possível pagar uma fatura anulada."
        if self.account_id and self.user_id and self.account.user_id != self.user_id:
            errors["account"] = "A conta pagadora deve pertencer ao mesmo usuário."
        if self.invoice_id and self.amount and self.amount != self.invoice.amount:
            errors["amount"] = "Esta etapa registra o pagamento integral da fatura."
        if self.invoice_id and self.paid_date and self.paid_date < self.invoice.closing_date:
            errors["paid_date"] = "A data do pagamento não pode ser anterior ao fechamento da fatura."
        if errors:
            raise ValidationError(errors)


class CardInvoiceAudit(models.Model):
    class Action(models.TextChoices):
        CLOSED = "closed", "Fechada"
        VOIDED = "voided", "Anulada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_invoice_audit_entries")
    invoice = models.ForeignKey(CardInvoice, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["invoice", "created_at"], name="idx_invoice_audit_created"),
            models.Index(fields=["user", "created_at"], name="idx_invoice_audit_user_time"),
        ]


class CardInvoicePaymentAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Registrado"
        UPDATED = "updated", "Alterado"
        CANCELLED = "cancelled", "Cancelado"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="card_invoice_payment_audit_entries")
    payment = models.ForeignKey(CardInvoicePayment, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["payment", "created_at"], name="idx_invoicepay_audit_created"),
            models.Index(fields=["user", "created_at"], name="idx_invoicepay_audit_user_time"),
        ]


class FinancialMovement(models.Model):
    class MovementType(models.TextChoices):
        INCOME = "income", "Receita"
        EXPENSE = "expense", "Despesa"
        TRANSFER = "transfer", "Transferência própria"
        ADJUSTMENT = "adjustment", "Ajuste de saldo"
        REFUND = "refund", "Estorno ou reembolso"

    class Status(models.TextChoices):
        PLANNED = "planned", "Previsto"
        PENDING = "pending", "Pendente"
        CONFIRMED = "confirmed", "Confirmado"
        RECONCILED = "reconciled", "Conciliado"
        CANCELLED = "cancelled", "Cancelado"

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        CONVERSATION = "conversation", "Conversa"
        IMPORT = "import", "Importação"

    class AdjustmentDirection(models.TextChoices):
        INCREASE = "increase", "Aumenta o saldo"
        DECREASE = "decrease", "Reduz o saldo"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="financial_movements")
    description = models.CharField(max_length=240)
    normalized_description = models.CharField(max_length=240, blank=True)
    original_description = models.CharField(max_length=240, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField(max_length=3, default="BRL")
    movement_type = models.CharField(max_length=16, choices=MovementType.choices)
    # Só vale para "Ajuste de saldo": diz se o ajuste aumenta ou reduz a conta.
    # Legado (anterior a esta correção) pode ficar vazio nesses registros.
    adjustment_direction = models.CharField(
        max_length=16, choices=AdjustmentDirection.choices, null=True, blank=True
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.CONFIRMED)
    source = models.CharField(max_length=16, choices=Source.choices, default=Source.MANUAL)
    competence_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    settlement_date = models.DateField(null=True, blank=True)
    account = models.ForeignKey(FinancialAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="movements")
    destination_account = models.ForeignKey(
        FinancialAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="incoming_transfers"
    )
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="movements")
    original_movement = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="refunds"
    )
    recurring_movement = models.ForeignKey(
        "RecurringMovement", null=True, blank=True, on_delete=models.PROTECT, related_name="generated_movements"
    )
    external_source = models.CharField(max_length=80, null=True, blank=True)
    external_reference = models.CharField(max_length=180, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-competence_date", "-created_at"]
        indexes = [
            models.Index(fields=["user", "competence_date"], name="idx_move_user_comp"),
            models.Index(fields=["user", "status", "competence_date"], name="idx_move_user_state"),
            models.Index(fields=["user", "settlement_date"], name="idx_move_user_settle"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_movement_positive_amount"),
            models.CheckConstraint(
                condition=(
                    (
                        Q(movement_type="transfer", account__isnull=False, destination_account__isnull=False)
                        & ~Q(account=F("destination_account"))
                    )
                    | (~Q(movement_type="transfer") & Q(destination_account__isnull=True))
                ),
                name="ck_movement_transfer_accounts",
            ),
            models.UniqueConstraint(
                fields=["user", "external_source", "external_reference"], name="uq_movement_external_ref"
            ),
            models.CheckConstraint(
                condition=Q(movement_type="adjustment") | Q(adjustment_direction__isnull=True),
                name="ck_movement_adjustment_direction_only",
            ),
            models.UniqueConstraint(
                fields=["recurring_movement", "competence_date"],
                condition=Q(recurring_movement__isnull=False),
                name="uq_recurring_competence",
            ),
        ]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.movement_type == self.MovementType.TRANSFER:
            if not self.account_id or not self.destination_account_id:
                errors["destination_account"] = "Transferências precisam de conta de origem e de destino."
            elif self.account_id == self.destination_account_id:
                errors["destination_account"] = "A conta de origem e a de destino devem ser diferentes."
            if self.category_id:
                errors["category"] = "Transferências próprias não são classificadas como receita ou despesa."
        elif self.destination_account_id:
            errors["destination_account"] = "Conta de destino só é usada em transferências próprias."

        # A obrigatoriedade da direção no ajuste é exigida pelo formulário (para
        # não duplicar a mensagem via full_clean); aqui só barramos o mal-uso.
        if self.movement_type != self.MovementType.ADJUSTMENT and self.adjustment_direction:
            errors["adjustment_direction"] = "A direção só vale para ajuste de saldo."

        if self.account_id and self.user_id and self.account.user_id != self.user_id:
            errors["account"] = "A conta deve pertencer ao mesmo usuário da movimentação."
        if self.destination_account_id and self.user_id and self.destination_account.user_id != self.user_id:
            errors["destination_account"] = "A conta deve pertencer ao mesmo usuário da movimentação."
        if self.category_id and self.user_id and self.category.user_id != self.user_id:
            errors["category"] = "A categoria deve pertencer ao mesmo usuário da movimentação."
        if self.category_id and self.movement_type in {self.MovementType.INCOME, self.MovementType.EXPENSE, self.MovementType.REFUND}:
            expected_kind = Category.Kind.INCOME if self.movement_type == self.MovementType.INCOME else Category.Kind.EXPENSE
            if self.category.kind != expected_kind:
                errors["category"] = "O tipo da categoria deve corresponder ao tipo da movimentação."

        try:
            contribution = self.goal_contribution
        except GoalContribution.DoesNotExist:
            contribution = None
        if contribution:
            expected_status = {
                GoalContribution.Status.PLANNED: self.Status.PLANNED,
                GoalContribution.Status.CONFIRMED: self.Status.CONFIRMED,
                GoalContribution.Status.CANCELLED: self.Status.CANCELLED,
            }[contribution.status]
            if (
                self.movement_type != self.MovementType.TRANSFER
                or self.amount != contribution.amount
                or self.account_id != (contribution.source_account_id if contribution.direction == GoalContribution.Direction.DEPOSIT else contribution.goal.reserve_account_id)
                or self.destination_account_id != (contribution.goal.reserve_account_id if contribution.direction == GoalContribution.Direction.DEPOSIT else contribution.source_account_id)
                or self.competence_date != contribution.date
                or self.status != expected_status
            ):
                errors["description"] = "Esta transferência é gerenciada pelo aporte do objetivo correspondente."

        try:
            debt_payment = self.debt_payment
        except DebtPayment.DoesNotExist:
            debt_payment = None
        if debt_payment:
            expected_status = {
                DebtPayment.Status.PLANNED: self.Status.PLANNED,
                DebtPayment.Status.CONFIRMED: self.Status.CONFIRMED,
                DebtPayment.Status.CANCELLED: self.Status.CANCELLED,
            }[debt_payment.status]
            if (
                self.movement_type != self.MovementType.EXPENSE
                or self.amount != debt_payment.amount
                or self.account_id != debt_payment.account_id
                or self.competence_date != debt_payment.date
                or self.status != expected_status
                or self.category_id != debt_payment.category_id
                or self.due_date != (debt_payment.date if debt_payment.status == DebtPayment.Status.PLANNED else None)
                or self.settlement_date != (debt_payment.date if debt_payment.status == DebtPayment.Status.CONFIRMED else None)
                or self.destination_account_id is not None
            ):
                errors["description"] = "Esta despesa é gerenciada pelo pagamento da dívida correspondente."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.description} ({self.amount} {self.currency})"


class FinancialMovementAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        CANCELLED = "cancelled", "Cancelada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="movement_audit_entries")
    movement = models.ForeignKey(FinancialMovement, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["movement", "created_at"], name="idx_audit_move_created"),
            models.Index(fields=["user", "created_at"], name="idx_audit_user_created"),
        ]


class RecurringMovement(models.Model):
    """Regra de receita/despesa/transferência mensal que gera movimentos previstos."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recurring_movements")
    description = models.CharField(max_length=240)
    movement_type = models.CharField(
        max_length=16,
        choices=[
            (FinancialMovement.MovementType.INCOME, "Receita"),
            (FinancialMovement.MovementType.EXPENSE, "Despesa"),
            (FinancialMovement.MovementType.TRANSFER, "Transferência própria"),
        ],
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    account = models.ForeignKey(FinancialAccount, on_delete=models.PROTECT, related_name="recurring_movements")
    destination_account = models.ForeignKey(
        FinancialAccount, null=True, blank=True, on_delete=models.PROTECT, related_name="recurring_incoming"
    )
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.PROTECT, related_name="recurring_movements"
    )
    day_of_month = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(31)]
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    note = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["description"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_recurring_amount_positive"),
            models.CheckConstraint(
                condition=Q(day_of_month__gte=1, day_of_month__lte=31), name="ck_recurring_day_range"
            ),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")),
                name="ck_recurring_end_after_start",
            ),
            models.CheckConstraint(
                condition=(
                    (
                        Q(movement_type="transfer", account__isnull=False, destination_account__isnull=False)
                        & ~Q(account=models.F("destination_account"))
                    )
                    | (~Q(movement_type="transfer") & Q(destination_account__isnull=True))
                ),
                name="ck_recurring_transfer_accounts",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "is_active", "day_of_month"], name="idx_recurring_user_active"),
            models.Index(fields=["user", "start_date"], name="idx_recurring_user_start"),
        ]

    def competence_in(self, year, month):
        """Data de competência do mês, ajustando dias inexistentes ao fim do mês."""
        last_day = monthrange(year, month)[1]
        return date(year, month, min(self.day_of_month, last_day))

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError

        errors = {}
        if self.movement_type == FinancialMovement.MovementType.TRANSFER:
            if not self.account_id or not self.destination_account_id:
                errors["destination_account"] = "Transferências precisam de conta de origem e de destino."
            elif self.account_id == self.destination_account_id:
                errors["destination_account"] = "A conta de origem e a de destino devem ser diferentes."
            if self.category_id:
                errors["category"] = "Transferências próprias não são classificadas como receita ou despesa."
        elif self.destination_account_id:
            errors["destination_account"] = "Conta de destino só é usada em transferências próprias."
        if self.account_id and self.user_id and self.account.user_id != self.user_id:
            errors["account"] = "A conta deve pertencer ao mesmo usuário."
        if self.destination_account_id and self.user_id and self.destination_account.user_id != self.user_id:
            errors["destination_account"] = "A conta de destino deve pertencer ao mesmo usuário."
        if self.category_id and self.user_id and self.category.user_id != self.user_id:
            errors["category"] = "A categoria deve pertencer ao mesmo usuário."
        if self.start_date and self.end_date and self.end_date < self.start_date:
            errors["end_date"] = "O término precisa ser igual ou posterior ao início."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.description


class RecurringMovementAudit(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Criada"
        UPDATED = "updated", "Alterada"
        CANCELLED = "cancelled", "Encerrada"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recurring_audit_entries")
    recurring = models.ForeignKey(RecurringMovement, on_delete=models.CASCADE, related_name="audit_entries")
    action = models.CharField(max_length=12, choices=Action.choices)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recurring", "created_at"], name="idx_recurring_audit_time"),
            models.Index(fields=["user", "created_at"], name="idx_recurring_audit_user"),
        ]
