"""Geração idempotente de movimentações previstas a partir de recorrências.

Cada competência (mês) de uma recorrência gera no máximo um movimento:
a verificação prévia é reforçada pela restrição única
`uq_recurring_competence` no banco. Movimentos já gerados nunca são
reescritos — alterações na regra valem somente para competências futuras.
"""

import re
import unicodedata
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import FinancialMovement, FinancialMovementAudit, RecurringMovement


def _normalize_description(text):
    normalized = unicodedata.normalize("NFKD", text or "")
    normalized = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", normalized).strip()[:240]


def _already_generated(recurring, competence):
    return FinancialMovement.objects.filter(
        recurring_movement=recurring,
        competence_date=competence,
    ).exists()


def _preview(recurring, competence):
    return {
        "recurring": recurring,
        "competence_date": competence,
        "description": recurring.description,
        "amount": recurring.amount,
        "movement_type": recurring.movement_type,
    }


def generate_for_month(user, year, month, recurring=None, dry_run=False):
    """Gera as movimentações previstas de um mês para as recorrências ativas."""
    queryset = RecurringMovement.objects.filter(user=user, is_active=True).select_related(
        "account", "destination_account", "category"
    )
    if recurring is not None:
        queryset = queryset.filter(pk=recurring.pk)

    created = []
    skipped = []
    for rule in queryset:
        competence = rule.competence_in(year, month)
        if competence < rule.start_date:
            skipped.append({**_preview(rule, competence), "reason": "antes do início da recorrência"})
            continue
        if rule.end_date and competence > rule.end_date:
            skipped.append({**_preview(rule, competence), "reason": "após o término da recorrência"})
            continue
        if _already_generated(rule, competence):
            skipped.append({**_preview(rule, competence), "reason": "competência já gerada"})
            continue
        if dry_run:
            created.append(_preview(rule, competence))
            continue
        try:
            with transaction.atomic():
                movement = FinancialMovement.objects.create(
                    user=user,
                    description=rule.description,
                    normalized_description=_normalize_description(rule.description),
                    original_description=rule.description[:240],
                    amount=rule.amount,
                    currency="BRL",
                    movement_type=rule.movement_type,
                    status=FinancialMovement.Status.PLANNED,
                    source=FinancialMovement.Source.MANUAL,
                    competence_date=competence,
                    due_date=competence,
                    settlement_date=None,
                    account=rule.account,
                    destination_account=rule.destination_account,
                    category=rule.category,
                    recurring_movement=rule,
                )
                from .views import movement_snapshot

                FinancialMovementAudit.objects.create(
                    user=user,
                    movement=movement,
                    action=FinancialMovementAudit.Action.CREATED,
                    after=movement_snapshot(movement),
                )
            created.append(movement)
        except IntegrityError:
            skipped.append({**_preview(rule, competence), "reason": "competência já gerada"})
    return {"created": created, "skipped": skipped, "dry_run": dry_run}


def next_competence(recurring, as_of=None):
    """Primeira competência ainda não gerada a partir do mês corrente."""
    as_of = as_of or timezone.localdate()
    cursor = date(as_of.year, as_of.month, 1)
    start_month = date(recurring.start_date.year, recurring.start_date.month, 1)
    if cursor < start_month:
        cursor = start_month
    for _ in range(240):
        competence = recurring.competence_in(cursor.year, cursor.month)
        if competence >= recurring.start_date:
            if recurring.end_date and competence > recurring.end_date:
                return None
            if not _already_generated(recurring, competence):
                return competence
        cursor = date(cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1)
    return None


def generate_next(recurring, as_of=None, dry_run=False):
    """Gera a próxima competência pendente de uma única recorrência."""
    if not recurring.is_active:
        return {
            "created": [],
            "skipped": [{"recurring": recurring, "competence_date": None, "reason": "recorrência inativa"}],
            "dry_run": dry_run,
        }
    competence = next_competence(recurring, as_of)
    if competence is None:
        return {
            "created": [],
            "skipped": [{"recurring": recurring, "competence_date": None, "reason": "sem próxima competência"}],
            "dry_run": dry_run,
        }
    return generate_for_month(
        recurring.user, competence.year, competence.month, recurring=recurring, dry_run=dry_run
    )


def stop_recurring(recurring, as_of=None):
    """Encerra a recorrência sem apagar o que já foi gerado.

    O término recua para o fim do mês anterior ao atual (respeitando um
    término já configurado e o início da regra), de modo que nenhuma nova
    competência futura seja gerada.
    """
    as_of = as_of or timezone.localdate()
    end_candidate = date(as_of.year, as_of.month, 1) - timedelta(days=1)
    if recurring.end_date and recurring.end_date < end_candidate:
        end_candidate = recurring.end_date
    if end_candidate < recurring.start_date:
        end_candidate = recurring.start_date
    recurring.is_active = False
    recurring.end_date = end_candidate
    recurring.save(update_fields=["is_active", "end_date", "updated_at"])
    return recurring
