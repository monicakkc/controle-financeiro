from django.contrib import admin

from .models import CardInvoice, CardInvoiceLine, CardInvoicePayment, CardPurchase, CardPurchaseAudit, CardTransaction, CardTransactionAudit, Category, CsvImportBatch, Debt, DebtAudit, DebtPayment, DebtPaymentAudit, FinancialAccount, FinancialGoal, GoalContribution, GoalContributionAudit, FinancialMovement, FinancialMovementAudit, PaymentCard, PrepaidCardEntry, PrepaidCardEntryAudit


@admin.register(CsvImportBatch)
class CsvImportBatchAdmin(admin.ModelAdmin):
    list_display = ("created_at", "file_name", "user", "account", "status", "row_count", "imported_count")
    list_filter = ("status", "created_at")
    search_fields = ("file_name", "account__name", "user__username")
    readonly_fields = ("user", "account", "file_name", "file_format", "delimiter", "headers", "rows", "mapping", "status", "row_count", "imported_count", "duplicate_count", "skipped_count", "created_at", "imported_at")


@admin.register(FinancialGoal)
class FinancialGoalAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "reserve_account", "target_amount", "target_date", "is_active")
    list_filter = ("is_active", "target_date")
    search_fields = ("name", "user__username", "reserve_account__name")
    readonly_fields = ("user", "name", "reserve_account", "target_amount", "initial_saved", "target_date", "note", "is_active", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GoalContribution)
class GoalContributionAdmin(admin.ModelAdmin):
    list_display = ("date", "goal", "direction", "source_account", "amount", "status", "user")
    list_filter = ("direction", "status", "date")
    search_fields = ("goal__name", "note", "user__username")
    readonly_fields = ("user", "goal", "direction", "source_account", "movement", "date", "amount", "status", "note", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GoalContributionAudit)
class GoalContributionAuditAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "contribution", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "contribution", "action", "before", "after", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Debt)
class DebtAdmin(admin.ModelAdmin):
    list_display = ("name", "creditor", "current_balance", "monthly_payment", "next_due_date", "is_active", "user")
    list_filter = ("is_active", "next_due_date")
    search_fields = ("name", "creditor", "user__username")
    readonly_fields = ("user", "name", "creditor", "original_amount", "current_balance", "monthly_payment", "remaining_installments", "monthly_interest_rate", "payoff_quote", "quote_remaining_installments", "next_due_date", "note", "is_active", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DebtAudit)
class DebtAuditAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "debt", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "debt", "action", "before", "after", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DebtPayment)
class DebtPaymentAdmin(admin.ModelAdmin):
    list_display = ("date", "debt", "amount", "account", "status", "user")
    list_filter = ("status", "date")
    search_fields = ("debt__name", "note", "user__username")
    readonly_fields = ("user", "debt", "account", "category", "movement", "date", "amount", "status", "note", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DebtPaymentAudit)
class DebtPaymentAuditAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "payment", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "payment", "action", "before", "after", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CardInvoice)
class CardInvoiceAdmin(admin.ModelAdmin):
    list_display = ("card", "closing_date", "due_date", "amount", "closed_at")
    list_filter = ("closing_date", "due_date")
    date_hierarchy = "due_date"


@admin.register(CardInvoiceLine)
class CardInvoiceLineAdmin(admin.ModelAdmin):
    list_display = ("invoice", "transaction", "amount")


@admin.register(CardInvoicePayment)
class CardInvoicePaymentAdmin(admin.ModelAdmin):
    list_display = ("paid_date", "invoice", "account", "amount", "is_cancelled")
    list_filter = ("is_cancelled", "paid_date")
    date_hierarchy = "paid_date"


@admin.register(PaymentCard)
class PaymentCardAdmin(admin.ModelAdmin):
    list_display = ("name", "card_type", "is_active", "paying_account")
    list_filter = ("card_type", "is_active")
    search_fields = ("name",)


@admin.register(CardTransaction)
class CardTransactionAdmin(admin.ModelAdmin):
    list_display = ("purchase_date", "description", "installment_number", "installment_count", "card", "category", "amount", "status")
    list_filter = ("status", "purchase_date", "card")
    search_fields = ("description",)
    date_hierarchy = "purchase_date"


@admin.register(CardTransactionAudit)
class CardTransactionAuditAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "transaction", "user")
    list_filter = ("action", "created_at")


@admin.register(CardPurchase)
class CardPurchaseAdmin(admin.ModelAdmin):
    list_display = ("purchase_date", "description", "card", "total_amount", "installment_count", "status")
    list_filter = ("status", "purchase_date", "card")
    search_fields = ("description",)
    date_hierarchy = "purchase_date"


@admin.register(CardPurchaseAudit)
class CardPurchaseAuditAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "purchase", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "purchase", "action", "before", "after", "created_at")


@admin.register(PrepaidCardEntry)
class PrepaidCardEntryAdmin(admin.ModelAdmin):
    list_display = ("event_date", "entry_type", "description", "card", "amount", "status")
    list_filter = ("entry_type", "status", "event_date", "card")
    search_fields = ("description",)
    date_hierarchy = "event_date"


@admin.register(PrepaidCardEntryAudit)
class PrepaidCardEntryAuditAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "entry", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "entry", "action", "before", "after", "created_at")


@admin.register(FinancialAccount)
class FinancialAccountAdmin(admin.ModelAdmin):
    list_display = ("name", "account_type", "opening_date", "is_active")
    list_filter = ("account_type", "is_active")
    search_fields = ("name",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "parent", "is_active")
    list_filter = ("kind", "is_active")
    search_fields = ("name",)


@admin.register(FinancialMovement)
class FinancialMovementAdmin(admin.ModelAdmin):
    list_display = ("competence_date", "description", "movement_type", "amount", "status", "account")
    list_filter = ("movement_type", "status", "source", "competence_date")
    search_fields = ("description", "normalized_description", "original_description")
    date_hierarchy = "competence_date"


@admin.register(FinancialMovementAudit)
class FinancialMovementAuditAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "movement", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "movement", "action", "before", "after", "created_at")
