from django.contrib import admin

from .models import CardInvoice, CardInvoiceAudit, CardInvoiceLine, CardInvoicePayment, CardInvoicePaymentAudit, CardPurchase, CardPurchaseAudit, CardTransaction, CardTransactionAudit, Category, CsvImportBatch, Debt, DebtAudit, DebtPayment, DebtPaymentAudit, FinancialAccount, FinancialAccountAudit, FinancialGoal, GoalContribution, GoalContributionAudit, FinancialMovement, FinancialMovementAudit, PaymentCard, PrepaidCardEntry, PrepaidCardEntryAudit, RecurringMovement, RecurringMovementAudit


class ReadOnlyModelAdmin(admin.ModelAdmin):
    """Admin apenas para consulta: finanças não são alteradas por aqui."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


def _admin_superuser_only(request):
    return bool(request.user.is_active and request.user.is_superuser)


admin.site.has_permission = _admin_superuser_only
admin.site.site_header = "Finanças pessoais (somente leitura)"
admin.site.site_title = "Finanças pessoais"
admin.site.index_title = "Consulta de dados"


@admin.register(CsvImportBatch)
class CsvImportBatchAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "file_name", "user", "account", "status", "row_count", "imported_count")
    list_filter = ("status", "created_at")
    search_fields = ("file_name", "account__name", "user__username")
    readonly_fields = ("user", "account", "file_name", "file_format", "delimiter", "headers", "rows", "mapping", "status", "row_count", "imported_count", "duplicate_count", "skipped_count", "created_at", "imported_at")


@admin.register(FinancialGoal)
class FinancialGoalAdmin(ReadOnlyModelAdmin):
    list_display = ("name", "user", "reserve_account", "target_amount", "target_date", "is_active")
    list_filter = ("is_active", "target_date")
    search_fields = ("name", "user__username", "reserve_account__name")
    readonly_fields = ("user", "name", "reserve_account", "target_amount", "initial_saved", "target_date", "note", "is_active", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GoalContribution)
class GoalContributionAdmin(ReadOnlyModelAdmin):
    list_display = ("date", "goal", "direction", "source_account", "amount", "status", "user")
    list_filter = ("direction", "status", "date")
    search_fields = ("goal__name", "note", "user__username")
    readonly_fields = ("user", "goal", "direction", "source_account", "movement", "date", "amount", "status", "note", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GoalContributionAudit)
class GoalContributionAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "contribution", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "contribution", "action", "before", "after", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Debt)
class DebtAdmin(ReadOnlyModelAdmin):
    list_display = ("name", "creditor", "current_balance", "monthly_payment", "next_due_date", "is_active", "user")
    list_filter = ("is_active", "next_due_date")
    search_fields = ("name", "creditor", "user__username")
    readonly_fields = ("user", "name", "creditor", "original_amount", "current_balance", "monthly_payment", "remaining_installments", "monthly_interest_rate", "payoff_quote", "quote_remaining_installments", "next_due_date", "note", "is_active", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DebtAudit)
class DebtAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "debt", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "debt", "action", "before", "after", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DebtPayment)
class DebtPaymentAdmin(ReadOnlyModelAdmin):
    list_display = ("date", "debt", "amount", "account", "status", "user")
    list_filter = ("status", "date")
    search_fields = ("debt__name", "note", "user__username")
    readonly_fields = ("user", "debt", "account", "category", "movement", "date", "amount", "status", "note", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DebtPaymentAudit)
class DebtPaymentAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "payment", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "payment", "action", "before", "after", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CardInvoice)
class CardInvoiceAdmin(ReadOnlyModelAdmin):
    list_display = ("card", "closing_date", "due_date", "amount", "closed_at")
    list_filter = ("closing_date", "due_date")
    date_hierarchy = "due_date"


@admin.register(CardInvoiceLine)
class CardInvoiceLineAdmin(ReadOnlyModelAdmin):
    list_display = ("invoice", "transaction", "amount")


@admin.register(CardInvoicePayment)
class CardInvoicePaymentAdmin(ReadOnlyModelAdmin):
    list_display = ("paid_date", "invoice", "account", "amount", "is_cancelled")
    list_filter = ("is_cancelled", "paid_date")
    date_hierarchy = "paid_date"


@admin.register(CardInvoiceAudit)
class CardInvoiceAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "invoice", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "invoice", "action", "before", "after", "created_at")


@admin.register(CardInvoicePaymentAudit)
class CardInvoicePaymentAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "payment", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "payment", "action", "before", "after", "created_at")


@admin.register(RecurringMovement)
class RecurringMovementAdmin(ReadOnlyModelAdmin):
    list_display = ("description", "movement_type", "amount", "day_of_month", "is_active", "start_date", "end_date")
    list_filter = ("movement_type", "is_active")
    search_fields = ("description",)


@admin.register(RecurringMovementAudit)
class RecurringMovementAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "recurring", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "recurring", "action", "before", "after", "created_at")


@admin.register(PaymentCard)
class PaymentCardAdmin(ReadOnlyModelAdmin):
    list_display = ("name", "card_type", "is_active", "paying_account")
    list_filter = ("card_type", "is_active")
    search_fields = ("name",)


@admin.register(CardTransaction)
class CardTransactionAdmin(ReadOnlyModelAdmin):
    list_display = ("purchase_date", "description", "installment_number", "installment_count", "card", "category", "amount", "status")
    list_filter = ("status", "purchase_date", "card")
    search_fields = ("description",)
    date_hierarchy = "purchase_date"


@admin.register(CardTransactionAudit)
class CardTransactionAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "transaction", "user")
    list_filter = ("action", "created_at")


@admin.register(CardPurchase)
class CardPurchaseAdmin(ReadOnlyModelAdmin):
    list_display = ("purchase_date", "description", "card", "total_amount", "installment_count", "status")
    list_filter = ("status", "purchase_date", "card")
    search_fields = ("description",)
    date_hierarchy = "purchase_date"


@admin.register(CardPurchaseAudit)
class CardPurchaseAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "purchase", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "purchase", "action", "before", "after", "created_at")


@admin.register(PrepaidCardEntry)
class PrepaidCardEntryAdmin(ReadOnlyModelAdmin):
    list_display = ("event_date", "entry_type", "description", "card", "amount", "status")
    list_filter = ("entry_type", "status", "event_date", "card")
    search_fields = ("description",)
    date_hierarchy = "event_date"


@admin.register(PrepaidCardEntryAudit)
class PrepaidCardEntryAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "entry", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "entry", "action", "before", "after", "created_at")


@admin.register(FinancialAccount)
class FinancialAccountAdmin(ReadOnlyModelAdmin):
    list_display = ("name", "account_type", "opening_date", "is_active")
    list_filter = ("account_type", "is_active")
    search_fields = ("name",)


@admin.register(FinancialAccountAudit)
class FinancialAccountAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "account", "user")
    list_filter = ("action", "created_at")


@admin.register(Category)
class CategoryAdmin(ReadOnlyModelAdmin):
    list_display = ("name", "kind", "parent", "is_active")
    list_filter = ("kind", "is_active")
    search_fields = ("name",)


@admin.register(FinancialMovement)
class FinancialMovementAdmin(ReadOnlyModelAdmin):
    list_display = ("competence_date", "description", "movement_type", "amount", "status", "account")
    list_filter = ("movement_type", "status", "source", "competence_date")
    search_fields = ("description", "normalized_description", "original_description")
    date_hierarchy = "competence_date"


@admin.register(FinancialMovementAudit)
class FinancialMovementAuditAdmin(ReadOnlyModelAdmin):
    list_display = ("created_at", "action", "movement", "user")
    list_filter = ("action", "created_at")
    readonly_fields = ("user", "movement", "action", "before", "after", "created_at")
