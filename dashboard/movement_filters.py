from decimal import Decimal

from django import forms
from django.db.models import Count, Q, Sum

from .models import Category, FinancialAccount, FinancialMovement

ZERO = Decimal("0.00")
ENTRY_TYPES = (FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.REFUND)
POSTED_STATUSES = (FinancialMovement.Status.CONFIRMED, FinancialMovement.Status.RECONCILED)


class MovementFilterForm(forms.Form):
    q = forms.CharField(
        label="Buscar",
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"placeholder": "Descrição, texto original ou histórico"}),
    )
    tipo = forms.ChoiceField(
        label="Tipo",
        required=False,
        choices=[("", "Todos")] + list(FinancialMovement.MovementType.choices),
    )
    conta = forms.ModelChoiceField(
        label="Conta",
        required=False,
        queryset=FinancialAccount.objects.none(),
        empty_label="Todas",
    )
    categoria = forms.ModelChoiceField(
        label="Categoria",
        required=False,
        queryset=Category.objects.none(),
        empty_label="Todas",
    )
    situacao = forms.ChoiceField(
        label="Situação",
        required=False,
        choices=[("", "Todas")] + list(FinancialMovement.Status.choices),
    )
    origem = forms.ChoiceField(
        label="Origem",
        required=False,
        choices=[("", "Todas")] + list(FinancialMovement.Source.choices),
    )
    de = forms.DateField(
        label="De",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    ate = forms.DateField(
        label="Até",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["conta"].queryset = FinancialAccount.objects.filter(user=user).order_by("name")
        self.fields["categoria"].queryset = Category.objects.filter(user=user, is_active=True).order_by("name")

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("de")
        end = cleaned.get("ate")
        if start and end and start > end:
            self.add_error("ate", "A data final precisa ser igual ou posterior à inicial.")
        return cleaned


def filter_movements(user, params=None):
    """Return the filter form, the filtered queryset and the period totals."""
    form = MovementFilterForm(params, user=user) if params is not None else MovementFilterForm(user=user)
    queryset = FinancialMovement.objects.filter(user=user).select_related(
        "account",
        "category",
        "destination_account",
        "debt_payment",
        "goal_contribution",
    )
    applied = True
    if form.is_bound:
        applied = form.is_valid()
        if applied:
            data = form.cleaned_data
            term = (data.get("q") or "").strip()
            if term:
                queryset = queryset.filter(
                    Q(description__icontains=term)
                    | Q(normalized_description__icontains=term)
                    | Q(original_description__icontains=term)
                )
            if data.get("tipo"):
                queryset = queryset.filter(movement_type=data["tipo"])
            if data.get("conta"):
                queryset = queryset.filter(
                    Q(account=data["conta"]) | Q(destination_account=data["conta"])
                )
            if data.get("categoria"):
                queryset = queryset.filter(category=data["categoria"])
            if data.get("situacao"):
                queryset = queryset.filter(status=data["situacao"])
            if data.get("origem"):
                queryset = queryset.filter(source=data["origem"])
            if data.get("de"):
                queryset = queryset.filter(competence_date__gte=data["de"])
            if data.get("ate"):
                queryset = queryset.filter(competence_date__lte=data["ate"])

    queryset = queryset.order_by("-competence_date", "-created_at")
    # Totais do filtro: cancelados nunca somam (mesma regra do painel). Sem um
    # filtro explícito de situação, só realizados (confirmado/conciliado) somam;
    # previsto/pendente só somam quando a pessoa filtra por essa situação.
    situacao = form.cleaned_data.get("situacao") if (form.is_bound and form.is_valid()) else ""
    totals_qs = queryset
    if not situacao:
        totals_qs = totals_qs.filter(status__in=POSTED_STATUSES)
    elif situacao == FinancialMovement.Status.CANCELLED:
        totals_qs = totals_qs.none()
    totals = totals_qs.aggregate(
        count=Count("id"),
        entries=Sum("amount", filter=Q(movement_type__in=ENTRY_TYPES)),
        expenses=Sum("amount", filter=Q(movement_type=FinancialMovement.MovementType.EXPENSE)),
        transfers=Sum("amount", filter=Q(movement_type=FinancialMovement.MovementType.TRANSFER)),
    )
    totals["count"] = queryset.count()
    totals = {
        "count": totals["count"] or 0,
        "entries": totals["entries"] or ZERO,
        "expenses": totals["expenses"] or ZERO,
        "transfers": totals["transfers"] or ZERO,
    }
    return form, queryset, totals, applied
