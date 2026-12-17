import csv
import hashlib
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
import io
import json
import os
import re
import unicodedata
import zipfile
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.contrib.auth import login as auth_login
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Max, Min, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_POST
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from django.utils import timezone

from .forms import CardInvoicePaymentForm, CardPurchaseForm, CardTransactionForm, CategoryForm, ConversationEntryTextForm, CsvImportCategoryRuleForm, CsvImportMappingForm, CsvImportUploadForm, DebtForm, DebtPaymentForm, FinancialAccountForm, FinancialGoalForm, GoalContributionForm, FinancialMovementForm, MonthlyBudgetForm, MonthlyBudgetRecurrenceForm, PaymentCardForm, PrepaidCardEntryForm, ProfileEditForm, RecurringMovementForm, RegistrationForm
from .models import CardInvoice, CardInvoiceAudit, CardInvoiceLine, CardInvoicePayment, CardInvoicePaymentAudit, CardPurchase, CardPurchaseAudit, CardTransaction, CardTransactionAudit, Category, CsvImportBatch, CsvImportCategoryRule, Debt, DebtAudit, DebtPayment, DebtPaymentAudit, FinancialAccount, FinancialAccountAudit, FinancialGoal, GoalContribution, GoalContributionAudit, FinancialMovement, FinancialMovementAudit, MonthlyBudget, MonthlyBudgetRecurrence, PaymentCard, PrepaidCardEntry, PrepaidCardEntryAudit, RecurringMovement, RecurringMovementAudit
from .services import account_reconciliation, charts_snapshot, consolidated_balance_before, dashboard_snapshot, financial_report_snapshot, monthly_budget_snapshot, upcoming_obligations
from .movement_filters import filter_movements
from .recurring_services import generate_for_month, generate_next, next_competence, stop_recurring
from .card_services import card_statement_snapshot, installment_schedule, invoice_dates, prepaid_card_balance
from .debt_services import card_installment_debts, debt_estimate
from .ofx import read_ofx as _read_ofx


def movement_snapshot(movement):
    return {
        "description": movement.description,
        "amount": format(movement.amount, "f"),
        "currency": movement.currency,
        "type": movement.get_movement_type_display(),
        "adjustment_direction": movement.get_adjustment_direction_display() if movement.adjustment_direction else None,
        "status": movement.get_status_display(),
        "competence_date": movement.competence_date.isoformat(),
        "due_date": movement.due_date.isoformat() if movement.due_date else None,
        "settlement_date": movement.settlement_date.isoformat() if movement.settlement_date else None,
        "account": movement.account.name if movement.account_id else None,
        "destination_account": movement.destination_account.name if movement.destination_account_id else None,
        "category": movement.category.name if movement.category_id else None,
        "source": movement.get_source_display(),
    }


def _account_snapshot(account):
    return {
        "name": account.name,
        "account_type": account.get_account_type_display(),
        "opening_balance": format(account.opening_balance, "f"),
        "opening_date": account.opening_date.isoformat(),
        "currency": account.currency,
        "is_active": account.is_active,
    }


def _goal_contribution_snapshot(contribution):
    return {
        "goal": contribution.goal.name,
        "date": contribution.date.isoformat(),
        "direction": contribution.get_direction_display(),
        "amount": format(contribution.amount, "f"),
        "source_account": contribution.source_account.name,
        "status": contribution.get_status_display(),
        "note": contribution.note,
    }


def _debt_snapshot(debt):
    return {
        "name": debt.name,
        "creditor": debt.creditor,
        "original_amount": format(debt.original_amount, "f") if debt.original_amount is not None else None,
        "current_balance": format(debt.current_balance, "f"),
        "monthly_payment": format(debt.monthly_payment, "f") if debt.monthly_payment is not None else None,
        "remaining_installments": debt.remaining_installments,
        "monthly_interest_rate": format(debt.monthly_interest_rate, "f") if debt.monthly_interest_rate is not None else None,
        "payoff_quote": format(debt.payoff_quote, "f") if debt.payoff_quote is not None else None,
        "quote_remaining_installments": debt.quote_remaining_installments,
        "next_due_date": debt.next_due_date.isoformat() if debt.next_due_date else None,
        "note": debt.note,
        "is_active": debt.is_active,
    }


def _debt_payment_snapshot(payment):
    return {
        "debt": payment.debt.name,
        "date": payment.date.isoformat(),
        "amount": format(payment.amount, "f"),
        "account": payment.account.name,
        "category": payment.category.name if payment.category_id else None,
        "status": payment.get_status_display(),
        "note": payment.note,
    }


def card_invoice_snapshot(invoice):
    return {
        "card": invoice.card.name,
        "period_start": invoice.period_start.isoformat(),
        "closing_date": invoice.closing_date.isoformat(),
        "due_date": invoice.due_date.isoformat(),
        "amount": format(invoice.amount, "f"),
        "revision": invoice.revision,
        "status": "Anulada" if invoice.is_cancelled else "Fechada",
        "voided_at": invoice.voided_at.isoformat() if invoice.voided_at else None,
    }


def card_invoice_payment_snapshot(payment):
    return {
        "invoice_card": payment.invoice.card.name,
        "invoice_due_date": payment.invoice.due_date.isoformat(),
        "account": payment.account.name if payment.account_id else None,
        "amount": format(payment.amount, "f"),
        "paid_date": payment.paid_date.isoformat(),
        "status": "Cancelado" if payment.is_cancelled else "Registrado",
    }


def _sync_debt_payment_movement(payment, user, *, created=False):
    movement = payment.movement
    before = movement_snapshot(movement) if movement and not created else None
    if not movement:
        movement = FinancialMovement(user=user)
        created = True
    movement.description = f"Pagamento de dívida · {payment.debt.name}"
    movement.normalized_description = _normalize_import_description(movement.description)
    movement.original_description = movement.description
    movement.amount = payment.amount
    movement.currency = "BRL"
    movement.movement_type = FinancialMovement.MovementType.EXPENSE
    movement.status = {
        DebtPayment.Status.PLANNED: FinancialMovement.Status.PLANNED,
        DebtPayment.Status.CONFIRMED: FinancialMovement.Status.CONFIRMED,
        DebtPayment.Status.CANCELLED: FinancialMovement.Status.CANCELLED,
    }[payment.status]
    movement.source = FinancialMovement.Source.MANUAL
    movement.competence_date = payment.date
    movement.due_date = payment.date if payment.status == DebtPayment.Status.PLANNED else None
    movement.settlement_date = payment.date if payment.status == DebtPayment.Status.CONFIRMED else None
    movement.account = payment.account
    movement.destination_account = None
    movement.category = payment.category
    movement.original_movement = None
    movement.full_clean()
    movement.save()
    payment.movement = movement
    payment.save(update_fields=["movement", "updated_at"])
    FinancialMovementAudit.objects.create(
        user=user,
        movement=movement,
        action=FinancialMovementAudit.Action.CREATED if created else FinancialMovementAudit.Action.UPDATED,
        before=before,
        after=movement_snapshot(movement),
    )


def _sync_goal_contribution_movement(contribution, user, *, created=False):
    movement = contribution.movement
    before = movement_snapshot(movement) if movement and not created else None
    if not movement:
        movement = FinancialMovement(user=user)
        created = True
    direction_label = "Aporte" if contribution.direction == GoalContribution.Direction.DEPOSIT else "Retirada"
    movement.description = f"{direction_label} · {contribution.goal.name}"
    movement.normalized_description = _normalize_import_description(movement.description)
    movement.original_description = movement.description
    movement.amount = contribution.amount
    movement.currency = "BRL"
    movement.movement_type = FinancialMovement.MovementType.TRANSFER
    movement.status = (
        FinancialMovement.Status.PLANNED
        if contribution.status == GoalContribution.Status.PLANNED
        else FinancialMovement.Status.CONFIRMED
        if contribution.status == GoalContribution.Status.CONFIRMED
        else FinancialMovement.Status.CANCELLED
    )
    movement.source = FinancialMovement.Source.MANUAL
    movement.competence_date = contribution.date
    movement.due_date = contribution.date if contribution.status == GoalContribution.Status.PLANNED else None
    movement.settlement_date = contribution.date if contribution.status == GoalContribution.Status.CONFIRMED else None
    if contribution.direction == GoalContribution.Direction.DEPOSIT:
        movement.account = contribution.source_account
        movement.destination_account = contribution.goal.reserve_account
    else:
        movement.account = contribution.goal.reserve_account
        movement.destination_account = contribution.source_account
    movement.category = None
    movement.original_movement = None
    movement.full_clean()
    movement.save()
    contribution.movement = movement
    contribution.save(update_fields=["movement", "updated_at"])
    FinancialMovementAudit.objects.create(
        user=user,
        movement=movement,
        action=FinancialMovementAudit.Action.CREATED if created else FinancialMovementAudit.Action.UPDATED,
        before=before,
        after=movement_snapshot(movement),
    )


CSV_IMPORT_SOURCE = "bank_csv"
CSV_IMPORT_MAX_ROWS = 2000


def _decode_csv(raw):
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("Não consegui ler o arquivo como UTF-8 ou Windows-1252.")


def _read_csv(raw, delimiter_choice):
    text = _decode_csv(raw)
    sample = text[:8192]
    date_headers = {"data", "date", "transaction date", "data da transacao", "data transacao", "data lancamento", "data da operacao"}
    description_headers = {"descricao", "description", "historico", "lancamento", "title", "memo", "detalhe", "detalhes"}
    amount_headers = {"valor", "amount", "value", "valor da transacao", "valor transacao"}

    def normalized_header(value):
        folded = _fold_import_text(value)
        return " ".join("".join(char if char.isalnum() else " " for char in folded).split())

    def parse_rows(candidate_delimiter):
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=candidate_delimiter)
        return [
            (reader.line_num, values)
            for values in reader
            if any(value.strip() for value in values)
        ]

    def detect_header(candidate_rows):
        for position, (_, values) in enumerate(candidate_rows[:50]):
            normalized_values = {normalized_header(value) for value in values}
            if (
                normalized_values & date_headers
                and normalized_values & description_headers
                and normalized_values & amount_headers
            ):
                return position
        return None

    parsed_rows = None
    header_position = None
    if delimiter_choice == "auto":
        candidates = []
        for candidate_delimiter in (";", ",", "\t"):
            try:
                candidate_rows = parse_rows(candidate_delimiter)
            except csv.Error:
                continue
            candidate_header = detect_header(candidate_rows)
            if candidate_header is not None:
                header_width = len(candidate_rows[candidate_header][1])
                following_rows = candidate_rows[candidate_header + 1:candidate_header + 21]
                consistent_rows = sum(1 for _, values in following_rows if len(values) <= header_width)
                candidates.append(((consistent_rows, -candidate_header), candidate_delimiter, candidate_rows, candidate_header))
        if candidates:
            _, delimiter, parsed_rows, header_position = max(candidates, key=lambda item: item[0])
        else:
            try:
                delimiter = csv.Sniffer().sniff(sample, delimiters=";,\t").delimiter
            except csv.Error:
                first_line = sample.splitlines()[0] if sample.splitlines() else ""
                delimiter = ";" if ";" in first_line else ","
    else:
        delimiter = delimiter_choice

    try:
        if parsed_rows is None:
            parsed_rows = parse_rows(delimiter)
        if not parsed_rows:
            raise ValueError("O arquivo está vazio.")
        if header_position is None:
            header_position = detect_header(parsed_rows)
        if header_position is None:
            header_position = 0
        header_row_number, first_row = parsed_rows[header_position]
        headers = []
        seen = {}
        for index, raw_header in enumerate(first_row, start=1):
            base = raw_header.strip() or f"Coluna {index}"
            seen[base] = seen.get(base, 0) + 1
            headers.append(base if seen[base] == 1 else f"{base} ({seen[base]})")
        rows = []
        for row_number, values in parsed_rows[header_position + 1:]:
            if len(values) > len(headers):
                raise ValueError(f"A linha {row_number} tem mais campos do que o cabeçalho. Confira o separador escolhido.")
            values = values + [""] * (len(headers) - len(values))
            rows.append({header: value.strip() for header, value in zip(headers, values)})
            if len(rows) > CSV_IMPORT_MAX_ROWS:
                raise ValueError(f"O arquivo excede o limite de {CSV_IMPORT_MAX_ROWS} linhas.")
    except csv.Error as exc:
        raise ValueError("Não consegui interpretar o CSV. Confira o separador e o cabeçalho.") from exc
    if not rows:
        raise ValueError("O arquivo tem cabeçalho, mas não contém linhas de dados.")
    return delimiter, headers, rows, header_row_number


def _normalize_import_description(value):
    return " ".join((value or "").split()).casefold()


def _category_rule_key(value):
    return " ".join(_fold_import_text(value).split())[:240]


def _fold_import_text(value):
    decomposed = unicodedata.normalize("NFKD", (value or "").casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


_ENTITY_STOPWORDS = {
    "conta", "cartao", "cartoes", "de", "do", "da", "dos", "das",
    "em", "no", "na", "o", "a", "um", "uma",
}


def _entity_tokens(name):
    tokens = [t for t in re.findall(r"[a-z0-9]+", _fold_import_text(name)) if t not in _ENTITY_STOPWORDS]
    return tokens or re.findall(r"[a-z0-9]+", _fold_import_text(name))


def _fuzzy_entity_match(candidates, normalized):
    """Casa entidade pelo nome completo ou por todos os tokens distintivos.

    Retorna (entidade ou None, nível, sugestões): nível Alta para nome exato
    ou cobertura total dos tokens; sugestões são os melhores casamentos
    parciais (>= 50% dos tokens), para a prévia oferecer correção rápida.
    """
    text_tokens = set(re.findall(r"[a-z0-9]+", normalized))
    exact, full, partial = [], [], []
    for cand in candidates:
        fname = _fold_import_text(cand.name).strip()
        if fname and fname in normalized:
            exact.append(cand)
            continue
        toks = list(dict.fromkeys(_entity_tokens(cand.name)))
        if not toks:
            continue
        hits = [t for t in toks if t in text_tokens]
        if not hits:
            continue
        coverage = len(set(hits)) / len(set(toks))
        if coverage >= 1:
            full.append(cand)
        elif coverage >= 0.5:
            partial.append((coverage, len(fname), cand))
    partial.sort(key=lambda item: (-item[0], -item[1]))
    suggestions = [cand for _cov, _len, cand in partial[:3]]
    if exact:
        best = max(exact, key=lambda c: len(_fold_import_text(c.name)))
        return best, "Alta", suggestions
    if full:
        best = max(full, key=lambda c: len(_entity_tokens(c.name)))
        return best, "Alta", suggestions
    return None, "Baixa", suggestions


_CONVERSATION_CATEGORY_KEYWORDS = {
    "mercado": {"mercado", "alimentacao", "supermercado"},
    "supermercado": {"mercado", "alimentacao", "supermercado"},
    "padaria": {"alimentacao", "mercado", "padaria"},
    "acougue": {"alimentacao", "mercado"},
    "feira": {"alimentacao", "mercado"},
    "hortifruti": {"alimentacao", "mercado"},
    "restaurante": {"alimentacao", "restaurante"},
    "lanche": {"alimentacao", "restaurante"},
    "pizza": {"alimentacao", "restaurante"},
    "ifood": {"alimentacao", "restaurante", "delivery"},
    "delivery": {"alimentacao", "restaurante"},
    "gasolina": {"transporte", "combustivel", "veiculo"},
    "combustivel": {"transporte", "combustivel", "veiculo"},
    "uber": {"transporte"},
    "taxi": {"transporte"},
    "onibus": {"transporte"},
    "estacionamento": {"transporte", "veiculo"},
    "pedagio": {"transporte", "veiculo"},
    "farmacia": {"saude"},
    "remedio": {"saude"},
    "medico": {"saude"},
    "dentista": {"saude"},
    "netflix": {"assinatura", "streaming", "lazer", "entretenimento"},
    "spotify": {"assinatura", "streaming", "lazer", "entretenimento"},
    "assinatura": {"assinatura", "streaming"},
    "aluguel": {"moradia", "casa"},
    "condominio": {"moradia", "casa"},
    "energia": {"moradia", "casa", "contas", "utilidades"},
    "internet": {"moradia", "casa", "contas", "utilidades", "assinatura"},
    "telefone": {"contas", "utilidades", "moradia"},
    "iptu": {"moradia", "casa", "contas"},
    "escola": {"educacao"},
    "mensalidade": {"educacao"},
    "curso": {"educacao"},
    "presente": {"lazer", "presentes"},
    "cinema": {"lazer", "entretenimento"},
    "salario": {"salario", "renda", "trabalho"},
    "venda": {"vendas", "renda"},
}

_PT_ONES = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4,
    "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9,
}
_PT_TEENS = {
    "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "quinze": 15,
    "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
}
_PT_TENS = {
    "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50,
    "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90,
}
_PT_HUNDREDS = {
    "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200, "trezentos": 300,
    "quatrocentos": 400, "quinhentos": 500, "seiscentos": 600,
    "setecentos": 700, "oitocentos": 800, "novecentos": 900,
}
_PT_NUMBER_WORDS = set(_PT_ONES) | set(_PT_TEENS) | set(_PT_TENS) | set(_PT_HUNDREDS) | {"mil", "e"}


def _pt_parse_below_1000(tokens):
    total = 0
    seen = False
    for token in tokens:
        if token == "e":
            continue
        if token in _PT_HUNDREDS:
            total += _PT_HUNDREDS[token]
        elif token in _PT_TENS:
            total += _PT_TENS[token]
        elif token in _PT_TEENS:
            total += _PT_TEENS[token]
        elif token in _PT_ONES:
            total += _PT_ONES[token]
        elif token.isdigit():
            total += int(token)
        else:
            return None
        seen = True
    return total if seen else None


def _pt_parse_int(tokens):
    tokens = [t for t in tokens if t != "e" or True]
    if "mil" in tokens:
        idx = tokens.index("mil")
        left = _pt_parse_below_1000(tokens[:idx]) if tokens[:idx] else 1
        right = _pt_parse_below_1000(tokens[idx + 1:]) if tokens[idx + 1:] else 0
        if left is None or right is None:
            return None
        return left * 1000 + right
    return _pt_parse_below_1000(tokens)


def _pt_word_amount(normalized):
    """Valor por extenso simples: '<inteiro> reais [e <centavos> centavos]'."""
    tokens = re.findall(r"[a-z]+|\d+", normalized)
    candidates = []
    for idx, token in enumerate(tokens):
        if token not in ("reais", "real"):
            continue
        start = idx
        while start > 0 and tokens[start - 1] in _PT_NUMBER_WORDS:
            start -= 1
        sequence = tokens[start:idx]
        if not sequence or sequence == ["e"]:
            continue
        reais = _pt_parse_int(sequence)
        if reais is None:
            continue
        centavos = 0
        if idx + 2 < len(tokens) and tokens[idx + 1] == "e":
            end = idx + 2
            while end < len(tokens) and tokens[end] in _PT_NUMBER_WORDS:
                end += 1
            if end < len(tokens) and tokens[end] in ("centavos", "centavo"):
                parsed = _pt_parse_int(tokens[idx + 2:end])
                if parsed is not None:
                    centavos = parsed
        candidates.append(Decimal(reais) + Decimal(centavos) / Decimal(100))
    distinct = set(candidates)
    return candidates[0] if len(distinct) == 1 else None


def _clean_conversation_description(original, matched_names=()):
    text = original
    text = re.sub(r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", text)
    text = re.sub(
        r"\b\d{1,2}\s+de\s+(?:janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)(?:\s+de\s+\d{2,4})?\b",
        " ", text, flags=re.IGNORECASE,
    )
    text = re.sub(r"\b(?:vencimento|vence|vencendo|no\s+dia|dia)(?:\s+dia)?\s+\d{1,2}\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:segunda|terça|terca|quarta|quinta|sexta|sábado|sabado|domingo)(?:-feira)?\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:mês|mes|semana)\s+que\s+vem\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:hoje|ontem|amanhã|amanha)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b(?:em\s+)?\d{1,2}\s*(?:x|parcelas?)\b", " ", text, flags=re.IGNORECASE)
    # Valor por extenso ("... reais e ... centavos") sai por tokens.
    words = text.split()
    folded_words = [_fold_import_text(w.strip(".,;:()")).strip() for w in words]
    drop = set()
    for idx, word in enumerate(folded_words):
        if word in ("reais", "real", "centavos", "centavo"):
            start = idx
            while start > 0 and (folded_words[start - 1] in _PT_NUMBER_WORDS or folded_words[start - 1].isdigit()):
                start -= 1
            drop.update(range(start, idx + 1))
            if word in ("reais", "real"):
                nxt = idx + 1
                while nxt < len(words) and folded_words[nxt] == "e":
                    drop.add(nxt)
                    nxt += 1
                while nxt < len(words) and (folded_words[nxt] in _PT_NUMBER_WORDS or folded_words[nxt].isdigit()):
                    drop.add(nxt)
                    nxt += 1
                if nxt < len(words) and folded_words[nxt] in ("centavos", "centavo"):
                    drop.add(nxt)
    if drop:
        text = " ".join(word for pos, word in enumerate(words) if pos not in drop)
    text = re.sub(r"R\$\s*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<![\d/])(?:\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+\.\d{2}|\d+(?:,\d{1,2})?)(?![\d/])", " ", text, count=1)
    verbs = (
        "tenho que pagar", "tenho que receber", "tenho que comprar",
        "preciso pagar", "preciso receber", "preciso comprar",
        "vou transferir", "vou pagar", "vou receber", "vou comprar", "vou gastar",
        "irei pagar", "irei receber", "irei comprar",
        "pretendo pagar", "pretendo receber", "pretendo comprar",
        "planejo pagar", "planejo receber", "planejo comprar",
        "paguei", "gastei", "comprei", "passei", "parcelei", "recebi", "ganhei",
        "transferi", "transfiro", "depositei", "depositou", "depositaram",
        "entrou", "caiu", "vendi", "comprar", "gastar", "pagar", "receber", "ganhar", "transferir",
    )
    for verb in verbs:
        text = re.sub(rf"\b{re.escape(verb)}\b", " ", text, count=1, flags=re.IGNORECASE)
    # Entidades casadas (conta/cartão/categoria) saem com o marcador anterior.
    for name in matched_names:
        if not name:
            continue
        folded = _fold_import_text(text)
        fname = _fold_import_text(name).strip()
        idx = folded.find(fname) if fname else -1
        end = idx + len(fname) if idx >= 0 else -1
        if idx < 0:
            for tok in _entity_tokens(name):
                found = re.search(rf"\b{re.escape(tok)}\b", folded)
                if found:
                    idx, end = found.start(), found.end()
                    break
        if idx < 0:
            continue
        start = idx
        prefix = folded[:idx].rstrip()
        changed = True
        while changed:
            changed = False
            for marker in ("conta", "cartao", "categoria", "na", "no", "em", "a", "o"):
                if prefix == marker or prefix.endswith(" " + marker):
                    start = len(prefix) - len(marker)
                    prefix = prefix[:start].rstrip()
                    changed = True
        text = (text[:start] + " " + text[end:]).strip()
    text = re.sub(r"\b(da|de|do)\s+(para|pra)\s+(a|o)?\s*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" ,.;:")
    while True:
        stripped = re.sub(r"^(de|do|da|em|no|na|a|o|e|com)\s+", "", text, flags=re.IGNORECASE)
        stripped = re.sub(r"\s+(de|da|do|em|no|na|para|com)$", "", stripped, flags=re.IGNORECASE)
        if stripped == text:
            break
        text = stripped
    if len(re.sub(r"[^0-9A-Za-zÀ-ÿ]", "", text)) < 2:
        return original[:240]
    return text[:240]


def _learn_conversation_category(user, kind, category, description):
    """Memoriza descrição -> categoria (mesma memória da importação)."""
    if not category or kind not in (Category.Kind.INCOME, Category.Kind.EXPENSE):
        return
    key = _fold_import_text(description).strip()[:240]
    if not key:
        return
    rule, created = CsvImportCategoryRule.objects.get_or_create(
        user=user, kind=kind, description_key=key, defaults={"category": category},
    )
    if not created and rule.category_id != category.pk:
        rule.category = category
    rule.use_count = (rule.use_count or 0) + 1
    rule.last_used_at = timezone.now()
    rule.save(update_fields=["category", "use_count", "last_used_at"])


def _parse_conversation_entry(text, user, force_kind=None):
    original = " ".join((text or "").split())
    normalized = _fold_import_text(original)
    if not original:
        raise ValueError("Escreva o que aconteceu ou o que está previsto.")
    if re.search(r"\b(fatura|pagamento\s+da\s+fatura|paguei\s+a\s+fatura)\b", normalized):
        raise ValueError("Pagamento de fatura não é compra nova. Registre-o em Cartões > Faturas para evitar duplicidade.")
    credit_cards_early = list(PaymentCard.objects.filter(
        user=user, is_active=True, card_type=PaymentCard.CardType.CREDIT
    ).order_by("name"))
    early_card, _early_card_level, _early_card_suggestions = _fuzzy_entity_match(credit_cards_early, normalized)
    expense_verb_card = re.search(r"\b(paguei|gastei|comprei|comprar|compra|passei|parcelei|gastar)\b", normalized)
    planned_aux_expense = re.search(
        r"\b(vou|irei|pretendo|planejo|preciso|tenho\s+que)\s+(comprar|gastar|pagar)\b", normalized
    )
    explicit_card_word = bool(
        re.search(r"\b(cartao|cartoes)\b", normalized) or re.search(r"\bno\s+credito\b", normalized)
    )
    explicit_account_word = bool(re.search(r"\b(conta|debito)\b", normalized))
    parcel_word = bool(
        re.search(r"\b\d{1,2}\s*x\b", normalized)
        or re.search(r"\b(parcelad\w+|parcelei)\b", normalized)
    )
    is_card_intent = bool(
        (explicit_card_word and expense_verb_card)
        or (early_card is not None and expense_verb_card and not explicit_account_word)
        or (parcel_word and expense_verb_card and (explicit_card_word or early_card is not None))
    )
    transfer_match = re.search(r"\b(transferi|transferir|transferencia|transfiro|transferirei)\b", normalized)
    if force_kind == "card_purchase":
        kind = "card_purchase"
        if re.search(r"\b(\d{1,2})\s*x\s*de\s*r\$", normalized):
            raise ValueError("Informe o valor total da compra, por exemplo ‘R$ 300 em 3x’; não consigo deduzir com segurança se o valor citado é da parcela ou da compra inteira.")
        is_planned = bool(planned_aux_expense)
        movement_type = FinancialMovement.MovementType.EXPENSE
    elif force_kind != "movement" and transfer_match:
        kind = "transfer"
        is_planned = bool(re.search(r"\b(vou|irei|pretendo|planejo)\s+transferir\b", normalized))
        movement_type = FinancialMovement.MovementType.TRANSFER
    elif force_kind != "movement" and is_card_intent:
        kind = "card_purchase"
        if re.search(r"\b(\d{1,2})\s*x\s*de\s*r\$", normalized):
            raise ValueError("Informe o valor total da compra, por exemplo ‘R$ 300 em 3x’; não consigo deduzir com segurança se o valor citado é da parcela ou da compra inteira.")
        is_planned = bool(planned_aux_expense)
        movement_type = FinancialMovement.MovementType.EXPENSE
    else:
        kind = "movement"
        planned_income = re.search(r"\b(vou|irei|pretendo|planejo|preciso|tenho\s+que)\s+(receber|ganhar)\b", normalized)
        planned_expense = re.search(r"\b(vou|irei|pretendo|planejo|preciso|tenho\s+que)\s+(pagar|gastar|comprar)\b", normalized)
        realized_income = re.search(r"\b(recebi|ganhei|entrou|caiu|depositou|depositaram|depositei|vendi)\b", normalized)
        realized_expense = re.search(r"\b(paguei|gastei|comprei|passei|parcelei)\b", normalized)
        intents = [
            (planned_income, FinancialMovement.MovementType.INCOME, True),
            (planned_expense, FinancialMovement.MovementType.EXPENSE, True),
            (realized_income, FinancialMovement.MovementType.INCOME, False),
            (realized_expense, FinancialMovement.MovementType.EXPENSE, False),
        ]
        matched = [item for item in intents if item[0]]
        if not matched:
            _month_names = "janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
            future_marker = (
                re.search(rf"\b(amanha|mes que vem|semana que vem|dia\s+\d{{1,2}}|{_month_names})\b", normalized)
                or re.search(r"\b\d{4}-\d|\b\d{1,2}/\d", normalized)
            )
            if re.search(r"\b(pagar|gastar|comprar)\b", normalized) and future_marker:
                matched = [(True, FinancialMovement.MovementType.EXPENSE, True)]
            elif re.search(r"\b(receber|ganhar)\b", normalized) and future_marker:
                matched = [(True, FinancialMovement.MovementType.INCOME, True)]
            elif re.search(r"\bsalario\b", normalized):
                matched = [(True, FinancialMovement.MovementType.INCOME, False)]
        if not matched and re.search(r"\bboleto\b", normalized):
            boleto_planned = bool(re.search(r"\b(vencimento|vence|para\s+pagar)\b", normalized))
            matched = [(True, FinancialMovement.MovementType.EXPENSE, boleto_planned)]
        if len(matched) != 1:
            raise ValueError("Não identifiquei com segurança receita, despesa, transferência ou compra no cartão. Tente uma frase como ‘Paguei R$ 84,90 no mercado hoje na conta Santander’ ou ‘Gastei R$ 200 no cartão Nubank em 3x ontem’.")
        _, movement_type, is_planned = matched[0]
    if re.search(r"\b(nao|nunca)\b", normalized):
        raise ValueError("A frase contém uma negação. Reescreva o lançamento afirmativo antes de continuar.")

    date_pattern = re.compile(
        r"\b(?P<ymd>\d{4}-\d{1,2}-\d{1,2})\b|"
        r"\b(?P<dmy>\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b"
    )
    date_match = date_pattern.search(original)
    today = timezone.localdate()
    explicit_day_match = re.search(r"\b(?:vencimento|vence|vencendo|no\s+dia|dia)(?:\s+dia)?\s+(\d{1,2})\b", normalized)
    _month_numbers = {
        "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
        "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
    }
    month_date_match = re.search(
        r"\b(?P<day>\d{1,2})\s+de\s+(?P<month>janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)(?:\s+de\s+(?P<year>\d{2,4}))?\b",
        normalized,
    )
    _weekday_numbers = {
        "segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6,
    }
    weekday_match = re.search(
        r"\b(segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?\b", normalized
    )
    mes_que_vem = bool(re.search(r"\bmes que vem\b", normalized))
    semana_que_vem = bool(re.search(r"\bsemana que vem\b", normalized))

    def _clamp_day(year_value, month_value, day_value):
        following = date(year_value + (month_value == 12), 1 if month_value == 12 else month_value + 1, 1)
        last_day = (following - timedelta(days=1)).day
        return date(year_value, month_value, min(day_value, last_day))
    if date_match:
        raw_date = date_match.group("ymd") or date_match.group("dmy")
        try:
            if date_match.group("ymd"):
                event_date = date.fromisoformat(raw_date)
            else:
                parts = [int(part) for part in raw_date.split("/")]
                day, month = parts[:2]
                year = parts[2] if len(parts) == 3 else today.year
                if year < 100:
                    year += 2000
                event_date = date(year, month, day)
        except ValueError as exc:
            raise ValueError("Não consegui interpretar a data. Use DD/MM/AAAA, por exemplo 15/01/2027.") from exc
        without_date = original[:date_match.start()] + " " + original[date_match.end():]
    elif month_date_match:
        _md_year = int(month_date_match.group("year")) if month_date_match.group("year") else today.year
        if _md_year < 100:
            _md_year += 2000
        event_date = _clamp_day(
            _md_year,
            _month_numbers[month_date_match.group("month")],
            int(month_date_match.group("day")),
        )
        if not month_date_match.group("year"):
            if is_planned and event_date <= today:
                event_date = _clamp_day(
                    _md_year + 1,
                    _month_numbers[month_date_match.group("month")],
                    int(month_date_match.group("day")),
                )
            elif not is_planned and event_date > today:
                event_date = _clamp_day(
                    _md_year - 1,
                    _month_numbers[month_date_match.group("month")],
                    int(month_date_match.group("day")),
                )
        without_date = re.sub(
            r"\b\d{1,2}\s+de\s+(?:janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)(?:\s+de\s+\d{2,4})?\b",
            " ",
            original,
            count=1,
            flags=re.IGNORECASE,
        )
    elif explicit_day_match:
        wanted_day = int(explicit_day_match.group(1))

        def _clamped(year_value, month_value):
            month_start = date(year_value, month_value, 1)
            following = date(year_value + (month_value == 12), 1 if month_value == 12 else month_value + 1, 1)
            last_day = (following - timedelta(days=1)).day
            return date(year_value, month_value, min(wanted_day, last_day))

        event_date = _clamped(today.year, today.month)
        if mes_que_vem:
            following = date(today.year + (today.month == 12), 1 if today.month == 12 else today.month + 1, 1)
            event_date = _clamped(following.year, following.month)
        elif is_planned and event_date <= today:
            following = date(today.year + (today.month == 12), 1 if today.month == 12 else today.month + 1, 1)
            event_date = _clamped(following.year, following.month)
        elif not is_planned and event_date > today:
            previous_last = date(today.year, today.month, 1) - timedelta(days=1)
            event_date = _clamped(previous_last.year, previous_last.month)
        without_date = re.sub(
            r"\b(?:vencimento|vence|vencendo|no\s+dia|dia)(?:\s+dia)?\s+\d{1,2}\b",
            " ",
            original,
            count=1,
            flags=re.IGNORECASE,
        )
    elif weekday_match:
        _target_weekday = _weekday_numbers[weekday_match.group(1)]
        if is_planned:
            _delta = (_target_weekday - today.weekday()) % 7 or 7
            event_date = today + timedelta(days=_delta)
        else:
            _delta = (today.weekday() - _target_weekday) % 7
            event_date = today - timedelta(days=_delta)
        without_date = re.sub(
            r"\b(?:segunda|terça|terca|quarta|quinta|sexta|sábado|sabado|domingo)(?:-feira)?\b",
            " ",
            original,
            count=1,
            flags=re.IGNORECASE,
        )
    elif semana_que_vem:
        event_date = today + timedelta(days=7)
        without_date = original
    elif re.search(r"\bamanha\b", normalized):
        event_date = today + timedelta(days=1)
        without_date = original
    elif re.search(r"\bontem\b", normalized):
        event_date = today - timedelta(days=1)
        without_date = original
    else:
        event_date = today
        without_date = original

    if is_planned and event_date <= today:
        raise ValueError("Para criar uma previsão, informe uma data futura exata, como 15/01/2027.")
    if not is_planned and event_date > today:
        raise ValueError("A data futura não combina com um lançamento realizado. Use ‘vou pagar’ ou ‘vou receber’ para uma previsão.")
    month_names = "janeiro|fevereiro|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
    if is_planned and not date_match and not explicit_day_match and not month_date_match and re.search(rf"\b(?:em|no|na)\s+(?:{month_names})\b", normalized):
        raise ValueError("Para uma previsão, informe também o dia, por exemplo 15/01/2027.")

    amount_source = re.sub(r"\b(?:em\s+)?\d{1,2}\s*(?:x|parcelas?)\b", " ", without_date, flags=re.IGNORECASE)
    amount_source = re.sub(
        r"(\d+)\s+reais?\s+e\s+(\d{1,2})\s+centavos?\b",
        lambda m: format(Decimal(m.group(1)) + Decimal(m.group(2)) / Decimal(100), "f").replace(".", ","),
        amount_source,
        flags=re.IGNORECASE,
    )
    if re.search(r"\b\d{1,2}\s*x\s*de\s*r\$", normalized):
        raise ValueError("Para evitar interpretar a parcela como valor total, informe apenas o total e a quantidade, como ‘R$ 300 em 3x’.")
    amount_pattern = re.compile(
        r"(?<![\d/])(?:\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+\.\d{2}|\d+(?:,\d{1,2})?)(?![\d/])"
    )
    amount_values = amount_pattern.findall(amount_source)

    def _amount_from_text(amount_text):
        if "," in amount_text:
            return Decimal(amount_text.replace(".", "").replace(",", "."))
        if "." in amount_text:
            _head, _tail = amount_text.rsplit(".", 1)
            if len(_tail) == 3:
                return Decimal(amount_text.replace(".", ""))
            return Decimal(amount_text)
        return Decimal(amount_text)

    word_amount = _pt_word_amount(normalized)
    try:
        if len(amount_values) == 1 and word_amount is None:
            amount = _amount_from_text(amount_values[0])
        elif not amount_values and word_amount is not None:
            amount = word_amount
        elif len(amount_values) == 1 and word_amount is not None:
            # Dígitos e por extenso na mesma frase: usa o valor digitado.
            amount = _amount_from_text(amount_values[0])
        else:
            raise ValueError("Não encontrei um único valor. Informe um valor em reais, como R$ 84,90.")
    except InvalidOperation as exc:
        raise ValueError("Não consegui interpretar o valor informado.") from exc
    if amount <= 0:
        raise ValueError("O valor precisa ser maior que zero.")

    category_kind = Category.Kind.INCOME if movement_type == FinancialMovement.MovementType.INCOME else Category.Kind.EXPENSE
    categories = list(Category.objects.filter(user=user, is_active=True, kind=category_kind).order_by("name"))
    category, category_level, category_suggestions = _fuzzy_entity_match(categories, normalized)
    if category is None:
        text_word_set = set(re.findall(r"[a-z0-9]+", normalized))
        suggested_categories = {}

        def _add_suggestion(cat, score):
            if cat is not None and cat.is_active:
                suggested_categories[cat.pk] = (score, cat)

        # Memória da importação (regras descrição -> categoria).
        for rule in CsvImportCategoryRule.objects.filter(
            user=user, kind=category_kind
        ).select_related("category"):
            rule_tokens = set(_entity_tokens(rule.description_key)) | set(
                re.findall(r"[a-z0-9]+", _fold_import_text(rule.description_key))
            )
            overlap = len({t for t in rule_tokens if len(t) >= 4} & text_word_set)
            if overlap:
                _add_suggestion(rule.category, overlap * 10)
        # Palavras-chave conhecidas -> tokens do nome da categoria.
        for keyword, target_tokens in _CONVERSATION_CATEGORY_KEYWORDS.items():
            if keyword not in text_word_set:
                continue
            for cat in categories:
                if set(_entity_tokens(cat.name)) & target_tokens:
                    _add_suggestion(cat, 5)
        # Histórico: descrições passadas parecidas com esta frase.
        if not suggested_categories:
            distinctive = {t for t in text_word_set if len(t) >= 4 and t not in _ENTITY_STOPWORDS}
            history_scores = {}
            category_by_id = {cat.pk: cat for cat in categories}
            past_movements = (
                FinancialMovement.objects.filter(
                    user=user, category__isnull=False, category__kind=category_kind,
                    status__in=(FinancialMovement.Status.CONFIRMED, FinancialMovement.Status.RECONCILED),
                )
                .select_related("category")
                .order_by("-created_at")[:200]
            )
            for past in past_movements.iterator():
                past_tokens = set(re.findall(
                    r"[a-z0-9]+",
                    _fold_import_text(past.normalized_description or past.description),
                ))
                overlap = len(distinctive & past_tokens)
                if overlap and past.category_id in category_by_id:
                    history_scores[past.category_id] = history_scores.get(past.category_id, 0) + overlap
            if history_scores:
                best_score = max(history_scores.values())
                best_ids = [cid for cid, score in history_scores.items() if score == best_score]
                if len(best_ids) == 1:
                    _add_suggestion(category_by_id[best_ids[0]], best_score)
        if suggested_categories:
            ranked = sorted(suggested_categories.values(), key=lambda item: -item[0])
            category_suggestions = [cat for _score, cat in ranked[:3]]
            if len(ranked) == 1 or ranked[0][0] > ranked[1][0]:
                category = ranked[0][1]
                category_level = "Média"
    date_was_inferred = (
        not date_match and not explicit_day_match and not month_date_match and not weekday_match
        and not mes_que_vem and not semana_que_vem
        and not re.search(r"\b(hoje|ontem|amanha)\b", normalized)
    )
    date_confidence = (
        "Baixa" if date_was_inferred
        else ("Média" if (explicit_day_match or month_date_match or weekday_match or mes_que_vem or semana_que_vem) and not date_match else "Alta")
    )

    def _missing_name(pattern):
        match = re.search(pattern, normalized)
        if not match:
            return None
        captured = re.split(r"\s+(?:em|hoje|ontem|amanha)\b", match.group(1).strip())[0].strip()
        return captured or None

    initial = {
        "description": original[:240],
        "amount": amount,
        "competence_date": event_date,
    }

    if kind == "card_purchase":
        card, card_level, card_suggestions = _fuzzy_entity_match(credit_cards_early, normalized)
        installment_match = re.search(r"\b(?:em\s+)?(?P<count>\d{1,2})\s*(?:x|parcelas?)\b", normalized)
        initial.update({
            "card": card.pk if card else None,
            "category": category.pk if category else None,
            "purchase_date": event_date,
            "total_amount": amount,
            "installment_count": int(installment_match.group("count")) if installment_match else 1,
            "status": CardPurchase.Status.PLANNED if is_planned else CardPurchase.Status.CONFIRMED,
        })
        initial["description"] = _clean_conversation_description(
            original,
            matched_names=[card.name if card else None, category.name if category else None],
        )
        missing_card = _missing_name(r"cartao\s+([a-z0-9 ]+)") if not card else None
        _all_accounts = list(FinancialAccount.objects.filter(user=user, is_active=True).order_by("name"))
        _acc_match, _acc_level, _acc_partials = _fuzzy_entity_match(_all_accounts, normalized)
        account_suggestions = ([_acc_match] if _acc_match else []) + [
            sug for sug in _acc_partials if _acc_match is None or sug.pk != _acc_match.pk
        ]
        return {"kind": kind, "initial": initial, "category": category, "account": None,
                "destination_account": None, "card": card, "date_was_inferred": date_was_inferred,
                "confidence": {
                    "Tipo": "Alta",
                    "Data": date_confidence,
                    "Valor": "Alta",
                    "Cartão": card_level if card else "Baixa",
                    "Categoria": category_level if category else "Baixa",
                },
                "suggestions": {
                    "cards": card_suggestions,
                    "categories": category_suggestions,
                    "accounts": account_suggestions,
                    "destination_accounts": [],
                },
                "unrecognized": [f"cartão “{missing_card}”"] if missing_card else []}

    accounts = list(FinancialAccount.objects.filter(user=user, is_active=True).order_by("name"))
    account = destination_account = None
    account_level = destination_level = "Baixa"
    account_suggestions = []
    destination_suggestions = []
    card_suggestions = []
    if kind == "transfer":
        sides = re.split(r"\s+par[ao]\s+", normalized, maxsplit=1)
        if len(sides) == 2:
            account, account_level, account_suggestions = _fuzzy_entity_match(accounts, sides[0])
            destination_account, destination_level, destination_suggestions = _fuzzy_entity_match(accounts, sides[1])
        initial["movement_type"] = movement_type
        initial["account"] = account.pk if account else None
        initial["destination_account"] = destination_account.pk if destination_account else None
    else:
        account, account_level, account_suggestions = _fuzzy_entity_match(accounts, normalized)
        if early_card is not None:
            card_suggestions = [early_card] + [
                sug for sug in _early_card_suggestions if sug.pk != early_card.pk
            ]
        elif _early_card_suggestions:
            card_suggestions = list(_early_card_suggestions)
        initial.update({
            "movement_type": movement_type,
            "due_date": event_date if is_planned else None,
            "settlement_date": None if is_planned else event_date,
            "account": account.pk if account else None,
            "category": category.pk if category else None,
        })
    initial["description"] = _clean_conversation_description(
        original,
        matched_names=[
            account.name if account else None,
            destination_account.name if destination_account else None,
            category.name if category else None,
        ],
    )
    initial["status"] = FinancialMovement.Status.PLANNED if is_planned else FinancialMovement.Status.CONFIRMED
    if kind == "transfer":
        entity_confidence = {
            "Conta de origem": account_level if account else "Baixa",
            "Conta de destino": destination_level if destination_account else "Baixa",
        }
    else:
        entity_confidence = {"Conta": account_level if account else "Baixa"}
    missing_account = _missing_name(r"conta\s+([a-z0-9 ]+)") if not account else None
    missing_destination = (
        _missing_name(r"para\s+(?:a\s+)?conta\s+([a-z0-9 ]+)")
        if kind == "transfer" and not destination_account
        else None
    )
    unrecognized = []
    if missing_account:
        unrecognized.append(f"conta “{missing_account}”")
    if missing_destination:
        unrecognized.append(f"conta de destino “{missing_destination}”")
    confidence = {
        "Tipo": "Alta",
        "Data": date_confidence,
        "Valor": "Alta",
        **entity_confidence,
    }
    if kind != "transfer":
        confidence["Categoria"] = category_level if category else "Baixa"
    return {"kind": kind, "initial": initial, "category": category, "account": account,
            "destination_account": destination_account, "card": None, "date_was_inferred": date_was_inferred,
            "confidence": confidence,
            "suggestions": {
                "accounts": account_suggestions,
                "cards": card_suggestions,
                "categories": category_suggestions,
                "destination_accounts": destination_suggestions,
            },
            "unrecognized": unrecognized}


def _looks_like_card_invoice_payment(description, card_names=()):
    text = _fold_import_text(description)
    if any(token in text for token in ("fatura", "cartao de credito", "pagto cartao", "pagamento cartao", "credit card")):
        return True
    return any((name := _fold_import_text(card_name)) and len(name) >= 4 and name in text for card_name in card_names)


def _parse_import_date(value, date_format):
    value = (value or "").strip()
    if not value:
        raise ValueError("data vazia")
    formats = {
        "dmy": ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"),
        "ymd": ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d"),
        "mdy": ("%m/%d/%Y", "%m-%d-%Y"),
        "auto": ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%m/%d/%Y", "%Y%m%d"),
    }
    for pattern in formats.get(date_format, formats["auto"]):
        try:
            return datetime.strptime(value[:10], pattern).date()
        except ValueError:
            continue
    raise ValueError("formato de data não reconhecido")


def _parse_import_amount(value):
    text = (value or "").strip().replace("\u00a0", "").replace(" ", "")
    if not text:
        raise ValueError("valor vazio")
    negative_parentheses = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    text = text.replace("R$", "").replace("BRL", "").replace("−", "-")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        if text.count(",") > 1:
            parts = text.split(",")
            text = "".join(parts[:-1]) + "." + parts[-1]
        else:
            text = text.replace(",", ".")
    elif text.count(".") > 1:
        parts = text.split(".")
        text = "".join(parts[:-1]) + "." + parts[-1]
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("valor não reconhecido") from exc
    if not amount.is_finite():
        raise ValueError("valor não reconhecido")
    if negative_parentheses:
        amount = -abs(amount)
    if amount == 0:
        raise ValueError("valor zero não pode ser importado")
    return amount


def _batch_is_card_import(batch):
    return bool(
        batch.file_format == CsvImportBatch.FileFormat.OFX
        and batch.rows
        and batch.rows[0].get("_kind") == "credit_card"
    )


def _preview_csv_batch(batch):
    mapping = batch.mapping
    category = None
    if mapping.get("default_category_id"):
        category = Category.objects.filter(user=batch.user, pk=mapping["default_category_id"]).first()
    parsed = []
    card_names = list(PaymentCard.objects.filter(
        user=batch.user, card_type=PaymentCard.CardType.CREDIT
    ).values_list("name", flat=True))
    rule_objects = list(
        CsvImportCategoryRule.objects.filter(user=batch.user).select_related("category", "category__parent")
    )
    rules = {
        (rule.kind, rule.description_key): rule.category
        for rule in rule_objects
        if rule.category.is_active
    }
    rules_by_kind = {}
    for rule in rule_objects:
        if rule.category.is_active:
            rules_by_kind.setdefault(rule.kind, []).append((rule.description_key, rule.category))
    is_card_import = bool(
        batch.file_format == CsvImportBatch.FileFormat.OFX
        and batch.rows
        and batch.rows[0].get("_kind") == "credit_card"
    )
    target_card = None
    if is_card_import and mapping.get("target_card_id"):
        target_card = PaymentCard.objects.filter(
            user=batch.user,
            pk=mapping["target_card_id"],
            is_active=True,
            card_type=PaymentCard.CardType.CREDIT,
        ).first()
    categories = list(Category.objects.filter(user=batch.user, is_active=True).select_related("parent").order_by("kind", "parent__name", "name"))
    for index, raw_row in enumerate(batch.rows):
        try:
            event_date = _parse_import_date(raw_row.get(mapping["date_column"], ""), mapping.get("date_format", "auto"))
            description = (raw_row.get(mapping["description_column"], "") or "").strip()
            if not description:
                raise ValueError("descrição vazia")
            if len(description) > 240:
                raise ValueError("descrição maior que o limite de 240 caracteres")
            signed_amount = _parse_import_amount(raw_row.get(mapping["amount_column"], ""))
            amount_mode = mapping.get("amount_mode", "negative_expense")
            if amount_mode == "all_expense":
                movement_type = FinancialMovement.MovementType.EXPENSE
            elif amount_mode == "all_income":
                movement_type = FinancialMovement.MovementType.INCOME
            elif amount_mode == "positive_expense":
                movement_type = FinancialMovement.MovementType.EXPENSE if signed_amount >= 0 else FinancialMovement.MovementType.INCOME
            else:
                movement_type = FinancialMovement.MovementType.INCOME if signed_amount >= 0 else FinancialMovement.MovementType.EXPENSE
            try:
                amount = abs(signed_amount).quantize(Decimal("0.01"))
            except InvalidOperation as exc:
                raise ValueError("valor excede o limite aceito") from exc
            if amount >= Decimal("1000000000000"):
                raise ValueError("valor excede o limite aceito")
            normalized = _normalize_import_description(description)
            category_kind = Category.Kind.INCOME if movement_type == FinancialMovement.MovementType.INCOME else Category.Kind.EXPENSE
            if category and category.kind != category_kind:
                raise ValueError("categoria padrão não corresponde ao tipo desta linha")
            rule_key = _category_rule_key(description)
            # Prioridade explícita: memória exata > memória similar > categoria padrão do mapeamento.
            learned_category = rules.get((category_kind, rule_key))
            category_for_row = None
            confidence = 0
            confidence_label = "Sem sugestão"
            suggestion_source = ""
            if learned_category is not None:
                category_for_row = learned_category
                confidence = 100
                confidence_label = "Alta"
                suggestion_source = "memória"
            else:
                row_tokens = set(rule_key.split())
                best_similar = None
                best_score = 0.0
                if row_tokens:
                    for candidate_key, candidate_category in rules_by_kind.get(category_kind, []):
                        candidate_tokens = set(candidate_key.split())
                        if not candidate_tokens:
                            continue
                        score = len(row_tokens & candidate_tokens) / len(row_tokens | candidate_tokens)
                        if score > best_score:
                            best_score = score
                            best_similar = candidate_category
                if best_similar is not None and best_score >= 0.5:
                    category_for_row = best_similar
                    confidence = round(best_score * 100)
                    confidence_label = "Alta" if confidence >= 80 else "Média"
                    suggestion_source = "memória (similar)"
                elif category and category.kind == category_kind:
                    category_for_row = category
                    confidence = 50
                    confidence_label = "Média"
                    suggestion_source = "padrão"
            override_id = (mapping.get("category_overrides") or {}).get(str(index))
            if override_id:
                override_category = next(
                    (item for item in categories if str(item.pk) == str(override_id) and item.kind == category_kind),
                    None,
                )
                if override_category is not None:
                    category_for_row = override_category
                    confidence = 100
                    confidence_label = "Alta"
                    suggestion_source = "aplicação em lote"
            category_options = [item for item in categories if item.kind == category_kind]
            reference_column = mapping.get("reference_column")
            external_id = (raw_row.get(reference_column, "") or "").strip() if reference_column else ""
            content_payload = "|".join((str(batch.account_id), event_date.isoformat(), movement_type, f"{amount:.2f}", normalized))
            legacy_reference = hashlib.sha256(content_payload.encode("utf-8")).hexdigest()
            if external_id:
                reference_payload = "|".join((str(batch.account_id), "bank_csv_id", external_id))
            else:
                reference_payload = content_payload
            external_reference = hashlib.sha256(reference_payload.encode("utf-8")).hexdigest()
            parsed.append({
                "index": index,
                "valid": True,
                "duplicate": False,
                "date": event_date,
                "description": description,
                "amount": amount,
                "movement_type": movement_type,
                "movement_type_label": FinancialMovement.MovementType(movement_type).label,
                "normalized_description": normalized,
                "external_reference": external_reference,
                "legacy_reference": legacy_reference,
                "category": category_for_row,
                "category_options": category_options,
                "category_rule_key": rule_key,
                "category_source": suggestion_source,
                "confidence": confidence,
                "confidence_label": confidence_label,
                "is_card_import": is_card_import,
                "is_card_payment": bool(is_card_import and signed_amount > 0),
                "category_kind": category_kind,
                "error": "",
                "possible_card_payment": movement_type == FinancialMovement.MovementType.EXPENSE
                and _looks_like_card_invoice_payment(description, card_names),
            })
        except (ValueError, KeyError) as exc:
            raw_preview = " · ".join(f"{key}: {value}" for key, value in raw_row.items() if value) or "Linha sem dados"
            parsed.append({"index": index, "valid": False, "duplicate": False, "error": str(exc), "raw": raw_row, "raw_preview": raw_preview})

    valid_rows = [row for row in parsed if row["valid"]]
    if valid_rows:
        references = {reference for row in valid_rows for reference in (row["external_reference"], row["legacy_reference"])}
        existing_refs = set(FinancialMovement.objects.filter(
            user=batch.user,
            external_source=CSV_IMPORT_SOURCE,
            external_reference__in=references,
        ).values_list("external_reference", flat=True))
        dates = [row["date"] for row in valid_rows]
        existing_rows_query = FinancialMovement.objects.filter(
            user=batch.user,
            account=batch.account,
            competence_date__gte=min(dates) - timedelta(days=2),
            competence_date__lte=max(dates) + timedelta(days=2),
            movement_type__in=[FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.EXPENSE],
        ).exclude(external_source=CSV_IMPORT_SOURCE)
        existing_rows = []
        for item in existing_rows_query.values("competence_date", "movement_type", "amount", "description", "normalized_description"):
            desc_key = _normalize_import_description(item["normalized_description"] or item["description"])
            existing_rows.append((item["competence_date"], item["movement_type"], item["amount"], desc_key))
        existing_card_transactions = []
        if is_card_import and target_card is not None:
            existing_card_transactions = [
                (item["purchase_date"], item["amount"], _normalize_import_description(item["description"]))
                for item in CardTransaction.objects.filter(
                    user=batch.user,
                    card=target_card,
                    purchase_date__gte=min(dates) - timedelta(days=2),
                    purchase_date__lte=max(dates) + timedelta(days=2),
                    amount__in=[row["amount"] for row in valid_rows],
                ).exclude(status=CardTransaction.Status.CANCELLED).values("purchase_date", "amount", "description")
            ]
        existing_card_payments = list(CardInvoicePayment.objects.filter(
            user=batch.user,
            account=batch.account,
            is_cancelled=False,
            invoice__is_cancelled=False,
            paid_date__gte=min(dates),
            paid_date__lte=max(dates),
            amount__in=[row["amount"] for row in valid_rows],
        ).select_related("invoice__card"))
        seen_refs = set()
        for row in valid_rows:
            tolerant_match = next(
                (
                    item_date for item_date, item_type, item_amount, item_desc in existing_rows
                    if item_type == row["movement_type"]
                    and item_amount == row["amount"]
                    and item_desc == row["normalized_description"]
                    and abs((item_date - row["date"]).days) <= 2
                ),
                None,
            )
            card_match_date = next(
                (
                    item_date for item_date, item_amount, item_desc in existing_card_transactions
                    if item_amount == row["amount"]
                    and item_desc == row["normalized_description"]
                    and abs((item_date - row["date"]).days) <= 2
                ),
                None,
            )
            matching_invoice_payment = next((payment for payment in existing_card_payments
                if payment.paid_date == row["date"]
                and payment.amount == row["amount"]
                and _looks_like_card_invoice_payment(row["description"], [payment.invoice.card.name])), None)
            row["duplicate"] = (
                row["external_reference"] in existing_refs
                or row["legacy_reference"] in existing_refs
                or tolerant_match is not None
                or card_match_date is not None
                or row["external_reference"] in seen_refs
                or matching_invoice_payment is not None
            )
            if matching_invoice_payment is not None:
                row["duplicate_reason"] = "Pagamento de fatura de cartão já registrado nesta conta."
            elif card_match_date is not None:
                row["duplicate_reason"] = (
                    f"Compra provável já registrada no cartão em {card_match_date.strftime('%d/%m/%Y')} "
                    "(tolerância de 2 dias)."
                )
            elif tolerant_match is not None:
                row["duplicate_reason"] = (
                    f"Movimentação provável já registrada em {tolerant_match.strftime('%d/%m/%Y')} "
                    "(tolerância de 2 dias)."
                )
            elif row["duplicate"]:
                row["duplicate_reason"] = "Movimentação já registrada ou repetida no arquivo."
            seen_refs.add(row["external_reference"])
    return parsed


def card_transaction_snapshot(item):
    return {
        "card": item.card.name,
        "description": item.description,
        "category": item.category.name,
        "amount": format(item.amount, "f"),
        "purchase_date": item.purchase_date.isoformat(),
        "status": item.get_status_display(),
        "installment": f"{item.installment_number}/{item.installment_count}" if item.purchase_plan_id else None,
    }


def card_purchase_snapshot(purchase):
    return {
        "card": purchase.card.name,
        "description": purchase.description,
        "category": purchase.category.name,
        "total_amount": format(purchase.total_amount, "f"),
        "purchase_date": purchase.purchase_date.isoformat(),
        "installment_count": purchase.installment_count,
        "status": purchase.get_status_display(),
    }


def prepaid_entry_snapshot(entry):
    return {
        "card": entry.card.name,
        "type": entry.get_entry_type_display(),
        "description": entry.description,
        "amount": format(entry.amount, "f"),
        "event_date": entry.event_date.isoformat(),
        "account": entry.account.name if entry.account_id else None,
        "category": entry.category.name if entry.category_id else None,
        "status": entry.get_status_display(),
    }


def _purchase_plan_is_locked(purchase):
    return purchase.installments.filter(invoice_lines__invoice__is_cancelled=False).exists()


def _create_purchase_installments(purchase, user):
    rows = []
    for item in installment_schedule(purchase.purchase_date, purchase.total_amount, purchase.installment_count):
        transaction_item = CardTransaction.objects.create(
            user=user,
            purchase_plan=purchase,
            card=purchase.card,
            category=purchase.category,
            description=purchase.description,
            amount=item["amount"],
            purchase_date=item["purchase_date"],
            installment_number=item["number"],
            installment_count=item["count"],
            status=purchase.status,
        )
        CardTransactionAudit.objects.create(
            user=user,
            transaction=transaction_item,
            action=CardTransactionAudit.Action.CREATED,
            after=card_transaction_snapshot(transaction_item),
        )
        rows.append(transaction_item)
    return rows


@login_required
def dashboard(request):
    today = timezone.localdate()
    year, month = _selected_period(request, today)
    context = dashboard_snapshot(request.user, year, month, today)
    context["conversation_form"] = ConversationEntryTextForm()
    last_action = None
    raw_last_action = request.session.get("conversation_last_action")
    if raw_last_action:
        if raw_last_action.get("kind") == "movement":
            movement = FinancialMovement.objects.filter(
                user=request.user, pk=raw_last_action.get("movement_id", "")
            ).first()
            if movement is not None:
                last_action = {"description": movement.description, "kind_label": "Movimentação"}
        elif raw_last_action.get("kind") == "card_purchase":
            purchase = CardPurchase.objects.filter(
                user=request.user, pk=raw_last_action.get("purchase_id", "")
            ).first()
            if purchase is not None:
                last_action = {"description": purchase.description, "kind_label": "Compra no cartão"}
    if last_action is None:
        # Sem ação na sessão (ex.: nova sessão após logout), recupera a última
        # movimentação criada por texto direto do banco para o Desfazer continuar
        # disponível. Compras de cartão seguem restritas à sessão da criação.
        latest = (
            FinancialMovement.objects.filter(user=request.user, source=FinancialMovement.Source.CONVERSATION)
            .exclude(status=FinancialMovement.Status.CANCELLED)
            .order_by("-created_at")
            .first()
        )
        if latest is not None:
            last_action = {"description": latest.description, "kind_label": "Movimentação"}
            request.session["conversation_last_action"] = {
                "kind": "movement",
                "movement_id": str(latest.pk),
                "description": latest.description,
            }
    context["last_conversation_action"] = last_action
    return render(request, "dashboard/home.html", context)


def user_register(request):
    if not getattr(settings, "ALLOW_REGISTRATION", True):
        messages.error(
            request,
            "O cadastro de novas contas está desativado nesta demonstração. "
            "Entre com o usuário de demonstração indicado na tela de login.",
        )
        return redirect("login")
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        auth_login(request, user)
        messages.success(request, "Conta criada. Bem-vindo(a) ao seu espaço financeiro.")
        return redirect("dashboard")
    return render(request, "registration/register.html", {"form": form})


@login_required
def profile_edit(request):
    form = ProfileEditForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Cadastro atualizado.")
        return redirect("profile_edit")
    return render(request, "registration/profile_edit.html", {"form": form})


@login_required
@require_POST
def account_self_delete(request):
    """Exclusão da própria conta pelo titular, com confirmação por senha."""
    from django.contrib.auth import logout as auth_logout

    password = request.POST.get("password", "")
    if not request.user.check_password(password):
        messages.error(request, "Senha incorreta. A conta não foi excluída.")
        return redirect("profile_edit")
    user = request.user
    auth_logout(request)
    user.delete()
    return redirect("login")


@login_required
def pending_obligations_list(request):
    today = timezone.localdate()
    try:
        days = int(request.GET.get("dias", 30))
    except (TypeError, ValueError):
        days = 30
    days = max(1, min(days, 365))
    only_overdue = request.GET.get("vencidas") == "1"

    result = upcoming_obligations(request.user, today, days=days)
    entries = result["entries"]
    if only_overdue:
        entries = [entry for entry in entries if entry["alert"] == "overdue"]

    reconciliation = account_reconciliation(request.user, today)
    return render(request, "dashboard/pending_obligations.html", {
        "entries": entries,
        "result": result,
        "days": days,
        "day_options": [7, 30, 90, 365],
        "only_overdue": only_overdue,
        "reconciliation_rows": reconciliation["rows"],
        "as_of": today,
    })


def _export_csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    elif isinstance(value, (date, datetime)):
        value = value.isoformat()
    else:
        value = str(value)
    # Prevent user supplied text from becoming a spreadsheet formula in Excel.
    if value.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        value = "'" + value
    return value


@login_required
def data_export(request):
    from django.apps import apps

    generated_at = timezone.localtime()
    archive_buffer = io.BytesIO()
    exported_tables = []

    with zipfile.ZipFile(archive_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for model in apps.get_app_config("dashboard").get_models():
            fields = list(model._meta.concrete_fields)
            field_names = [field.attname for field in fields]
            if any(field.name == "user" for field in fields):
                queryset = model.objects.filter(user_id=request.user.pk)
            elif model is CardInvoiceLine:
                queryset = model.objects.filter(invoice__user_id=request.user.pk)
            else:
                continue

            csv_buffer = io.StringIO(newline="")
            writer = csv.writer(csv_buffer, lineterminator="\r\n")
            writer.writerow(field_names)
            row_count = 0
            for obj in queryset.order_by("pk").iterator(chunk_size=1000):
                writer.writerow(_export_csv_cell(getattr(obj, field_name)) for field_name in field_names)
                row_count += 1

            file_name = f"dados/{model._meta.model_name}.csv"
            archive.writestr(file_name, "\ufeff" + csv_buffer.getvalue())
            exported_tables.append({"arquivo": file_name, "registros": row_count})

        manifest = {
            "formato": "organizacao-financeira-csv-v1",
            "gerado_em": generated_at.isoformat(),
            "tabelas": exported_tables,
        }
        archive.writestr("manifesto.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr(
            "LEIA-ME.txt",
            "Exportação dos registros financeiros da conta autenticada.\n"
            "Cada arquivo em dados/ corresponde a um cadastro ou histórico do sistema.\n"
            "Campos *_id preservam os vínculos entre arquivos; use os IDs para cruzar os registros.\n"
            "Campos de data usam ISO 8601; JSON em campos CSV fica serializado como texto.\n"
            "Textos iniciados por =, +, - ou @ recebem apóstrofo de segurança para evitar fórmulas em planilhas.\n"
            "O arquivo inclui lançamentos cancelados, previsões, importações e históricos da conta.\n",
        )

    response = HttpResponse(archive_buffer.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="organizacao-financeira-{generated_at:%Y%m%d-%H%M%S}.zip"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def financial_reports(request):
    year, month = _selected_period(request)
    return render(request, "dashboard/reports.html", financial_report_snapshot(request.user, year, month))


def _chart_filter(request, param, model, **filters):
    raw = request.GET.get(param)
    if not raw:
        return None
    try:
        return model.objects.filter(user=request.user, **filters).get(pk=raw)
    except (model.DoesNotExist, ValidationError, ValueError, TypeError):
        return None


def _chart_filters(request):
    account = _chart_filter(request, "conta", FinancialAccount, is_active=True)
    card = _chart_filter(
        request, "cartao", PaymentCard, is_active=True, card_type=PaymentCard.CardType.CREDIT
    )
    category = _chart_filter(request, "categoria", Category, is_active=True)
    return account, card, category


@login_required
def financial_charts(request):
    year, month = _selected_period(request)
    account, card, category = _chart_filters(request)
    context = charts_snapshot(request.user, year, month, account=account, card=card, category=category)
    context.update({
        "accounts": FinancialAccount.objects.filter(user=request.user, is_active=True).order_by("name"),
        "cards": PaymentCard.objects.filter(
            user=request.user, is_active=True, card_type=PaymentCard.CardType.CREDIT
        ).order_by("name"),
        "categories": Category.objects.filter(user=request.user, is_active=True).order_by("kind", "name"),
        "selected_account": str(account.pk) if account else "",
        "selected_card": str(card.pk) if card else "",
        "selected_category": str(category.pk) if category else "",
    })
    return render(request, "dashboard/charts.html", context)


@login_required
def financial_charts_csv(request):
    from .templatetags.formatting import brl

    year, month = _selected_period(request)
    account, card, category = _chart_filters(request)
    snapshot = charts_snapshot(request.user, year, month, account=account, card=card, category=category)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="graficos-{year}-{month:02d}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Série mensal (12 meses)"])
    writer.writerow(["Mês", "Receitas", "Despesas líquidas", "Resultado", "Resultado acumulado"])
    for row in snapshot["series"]:
        writer.writerow([row["label"], brl(row["income"]), brl(row["expenses"]), brl(row["result"]), brl(row["cumulative_result"])])
    writer.writerow([])
    writer.writerow(["Evolução do saldo consolidado"])
    writer.writerow(["Mês", "Saldo"])
    for row in snapshot["balance_rows"]:
        writer.writerow([row["label"], brl(row["balance"])])
    writer.writerow([])
    writer.writerow(["Distribuição de despesas por categoria", snapshot["period_label"]])
    writer.writerow(["Categoria", "Valor", "% do total"])
    for row in snapshot["distribution"]["expenses"]:
        writer.writerow([row["category_name"], brl(row["amount"]), f"{row['percent']:.1f}%".replace(".", ",")])
    writer.writerow([])
    writer.writerow(["Orçamento previsto x realizado", snapshot["period_label"]])
    writer.writerow(["Categoria", "Planejado", "Realizado", "% do planejado"])
    for row in snapshot["budget"]["rows"]:
        writer.writerow([row["category_name"], brl(row["planned"]), brl(row["actual"]), f"{row['percent']:.1f}%".replace(".", ",")])
    return response


@login_required
def debt_list(request):
    from django.core.paginator import Paginator

    debts = Debt.objects.filter(user=request.user).order_by("-is_active", "next_due_date", "name")
    for debt in debts:
        debt.estimate = debt_estimate(debt)
    paginator = Paginator(debts, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    active_debts = [debt for debt in page_obj.object_list if debt.is_active]
    payments = (
        DebtPayment.objects.filter(user=request.user)
        .select_related("debt", "account", "category")
        .order_by("date", "created_at")
    )
    card_installments = card_installment_debts(request.user)
    active_total = sum((debt.current_balance for debt in active_debts), Decimal("0.00"))
    monthly_total = sum((debt.monthly_payment for debt in active_debts if debt.monthly_payment is not None), Decimal("0.00"))
    estimated_total = sum((debt.estimate["settlement_estimate"] for debt in active_debts if debt.estimate["settlement_estimate"] is not None), Decimal("0.00"))
    estimated_count = sum(1 for debt in active_debts if debt.estimate["settlement_estimate"] is not None)
    return render(request, "dashboard/debts.html", {
        "debts": page_obj.object_list,
        "page_obj": page_obj,
        "payments": payments,
        "active_total": active_total,
        "monthly_total": monthly_total,
        "estimated_total": estimated_total,
        "estimated_count": estimated_count,
        "card_installments": card_installments,
        "card_installments_total": sum((row["open_amount"] for row in card_installments), Decimal("0.00")),
    })


@login_required
def debt_create(request):
    form = DebtForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            debt = form.save(commit=False)
            debt.user = request.user
            debt.save()
            DebtAudit.objects.create(
                user=request.user,
                debt=debt,
                action=DebtAudit.Action.CREATED,
                after=_debt_snapshot(debt),
            )
        messages.success(request, "Dívida cadastrada.")
        return redirect("debt_list")
    return render(request, "dashboard/debt_form.html", {"form": form, "editing": False})


@login_required
def debt_edit(request, debt_id):
    debt = get_object_or_404(Debt, user=request.user, pk=debt_id)
    form = DebtForm(request.POST or None, user=request.user, instance=debt)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            before = _debt_snapshot(debt)
            debt = form.save()
            DebtAudit.objects.create(
                user=request.user,
                debt=debt,
                action=DebtAudit.Action.UPDATED,
                before=before,
                after=_debt_snapshot(debt),
            )
        messages.success(request, "Dívida atualizada; o histórico foi preservado.")
        return redirect("debt_list")
    return render(request, "dashboard/debt_form.html", {"form": form, "editing": True, "debt": debt})


@login_required
@require_POST
def debt_toggle(request, debt_id):
    with transaction.atomic():
        debt = get_object_or_404(Debt.objects.select_for_update(), user=request.user, pk=debt_id)
        before = _debt_snapshot(debt)
        debt.is_active = not debt.is_active
        debt.save(update_fields=["is_active", "updated_at"])
        DebtAudit.objects.create(
            user=request.user,
            debt=debt,
            action=DebtAudit.Action.STATUS_CHANGED,
            before=before,
            after=_debt_snapshot(debt),
        )
    messages.success(request, "Dívida reativada." if debt.is_active else "Dívida arquivada; os dados e o histórico foram preservados.")
    return redirect("debt_list")


@login_required
def debt_history(request, debt_id):
    debt = get_object_or_404(Debt, user=request.user, pk=debt_id)
    return render(request, "dashboard/debt_history.html", {
        "debt": debt,
        "entries": debt.audit_entries.filter(user=request.user),
    })


@login_required
def debt_payment_create(request, debt_id):
    debt = get_object_or_404(Debt, user=request.user, pk=debt_id, is_active=True)
    today = timezone.localdate()
    payment_date = debt.next_due_date or today
    initial = {
        "date": payment_date,
        "amount": debt.monthly_payment,
        "status": DebtPayment.Status.PLANNED if payment_date > today else DebtPayment.Status.CONFIRMED,
    }
    form = DebtPaymentForm(request.POST or None, user=request.user, debt=debt, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            payment = form.save(commit=False)
            payment.user = request.user
            payment.debt = debt
            payment.save()
            _sync_debt_payment_movement(payment, request.user, created=True)
            DebtPaymentAudit.objects.create(
                user=request.user,
                payment=payment,
                action=DebtPaymentAudit.Action.CREATED,
                after=_debt_payment_snapshot(payment),
            )
        messages.success(request, "Pagamento registrado como movimentação; o saldo da dívida continua sendo atualizado manualmente.")
        return redirect("debt_list")
    return render(request, "dashboard/debt_payment_form.html", {"form": form, "debt": debt, "editing": False})


@login_required
def debt_payment_edit(request, payment_id):
    payment = get_object_or_404(DebtPayment.objects.select_related("debt", "movement"), user=request.user, pk=payment_id)
    if payment.status == DebtPayment.Status.CANCELLED:
        messages.error(request, "Pagamentos cancelados ficam somente para consulta.")
        return redirect("debt_list")
    form = DebtPaymentForm(request.POST or None, user=request.user, debt=payment.debt, instance=payment)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            before = _debt_payment_snapshot(payment)
            payment = form.save(commit=False)
            payment.user = request.user
            payment.debt = form.instance.debt
            payment.save()
            _sync_debt_payment_movement(payment, request.user)
            payment.refresh_from_db()
            DebtPaymentAudit.objects.create(
                user=request.user,
                payment=payment,
                action=DebtPaymentAudit.Action.UPDATED,
                before=before,
                after=_debt_payment_snapshot(payment),
            )
        messages.success(request, "Pagamento atualizado; saldo, orçamento e projeção foram sincronizados.")
        return redirect("debt_list")
    return render(request, "dashboard/debt_payment_form.html", {"form": form, "debt": payment.debt, "payment": payment, "editing": True})


@login_required
@require_POST
def debt_payment_cancel(request, payment_id):
    with transaction.atomic():
        payment = get_object_or_404(DebtPayment.objects.select_for_update().select_related("debt", "movement"), user=request.user, pk=payment_id)
        if payment.status != DebtPayment.Status.CANCELLED:
            before = _debt_payment_snapshot(payment)
            payment.status = DebtPayment.Status.CANCELLED
            payment.save(update_fields=["status", "updated_at"])
            _sync_debt_payment_movement(payment, request.user)
            DebtPaymentAudit.objects.create(
                user=request.user,
                payment=payment,
                action=DebtPaymentAudit.Action.CANCELLED,
                before=before,
                after=_debt_payment_snapshot(payment),
            )
    messages.success(request, "Pagamento cancelado; a movimentação vinculada também foi anulada e o histórico foi preservado.")
    return redirect("debt_list")


@login_required
def debt_payment_history(request, payment_id):
    payment = get_object_or_404(DebtPayment.objects.select_related("debt"), user=request.user, pk=payment_id)
    return render(request, "dashboard/debt_payment_history.html", {
        "payment": payment,
        "entries": payment.audit_entries.filter(user=request.user),
    })


def _selected_period(request, today=None):
    today = today or timezone.localdate()
    source = request.POST if request.method == "POST" else request.GET
    try:
        year = int(source.get("ano", source.get("year", today.year)))
        month = int(source.get("mes", source.get("month", today.month)))
        if not 2000 <= year <= 2100 or not 1 <= month <= 12:
            raise ValueError
    except (TypeError, ValueError):
        year, month = today.year, today.month
        if request.method == "GET" and request.GET and any(
            key in request.GET for key in ("mes", "ano", "month", "year")
        ):
            messages.warning(request, "Período inválido recebido; mostrando o mês atual.")
    return year, month


@login_required
def budget_list(request):
    today = timezone.localdate()
    year, month = _selected_period(request, today)
    context = monthly_budget_snapshot(request.user, year, month, today)
    context["user_accounts"] = FinancialAccount.objects.filter(
        user=request.user, is_active=True
    ).exclude(account_type=FinancialAccount.AccountType.PREPAID).order_by("name")
    context["user_credit_cards"] = PaymentCard.objects.filter(
        user=request.user, is_active=True, card_type=PaymentCard.CardType.CREDIT
    ).order_by("name")
    return render(request, "dashboard/budgets.html", context)


@login_required
def budget_create(request):
    today = timezone.localdate()
    year, month = _selected_period(request, today)
    form = MonthlyBudgetForm(
        request.POST or None,
        user=request.user,
        initial={"year": year, "month": month},
    )
    if request.method == "POST" and form.is_valid():
        budget = form.save(commit=False)
        budget.user = request.user
        budget.save()
        messages.success(request, "Plano mensal salvo.")
        query = urlencode({"mes": budget.month, "ano": budget.year})
        return redirect(f"{reverse('budget_list')}?{query}")
    has_categories = Category.objects.filter(user=request.user, is_active=True).exists()
    return render(request, "dashboard/budget_form.html", {"form": form, "editing": False, "has_categories": has_categories})


@login_required
@require_POST
def budget_copy_previous(request):
    today = timezone.localdate()
    year, month = _selected_period(request, today)
    if (year, month) < (today.year, today.month):
        messages.error(request, "Só é possível copiar planos para o mês atual ou um mês futuro.")
        query = urlencode({"mes": month, "ano": year})
        return redirect(f"{reverse('budget_list')}?{query}")

    previous_year, previous_month = (year - 1, 12) if month == 1 else (year, month - 1)
    previous_budgets = MonthlyBudget.objects.filter(
        user=request.user, year=previous_year, month=previous_month
    ).select_related("category")
    created = 0
    skipped = 0
    for source in previous_budgets:
        _, was_created = MonthlyBudget.objects.get_or_create(
            user=request.user,
            category=source.category,
            year=year,
            month=month,
            defaults={"amount": source.amount, "note": source.note},
        )
        created += int(was_created)
        skipped += int(not was_created)

    if created:
        messages.success(request, f"{created} novo(s) plano(s) copiado(s); {skipped} plano(s) já existente(s) preservado(s).")
    else:
        messages.info(request, "Não havia planos novos para copiar do mês anterior; os valores existentes foram preservados.")
    query = urlencode({"mes": month, "ano": year})
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
def budget_edit(request, budget_id):
    today = timezone.localdate()
    budget = get_object_or_404(MonthlyBudget, user=request.user, pk=budget_id)
    if (budget.year, budget.month) < (today.year, today.month):
        messages.error(request, "Orçamentos de meses encerrados ficam bloqueados para preservar o histórico.")
        query = urlencode({"mes": budget.month, "ano": budget.year})
        return redirect(f"{reverse('budget_list')}?{query}")
    form = MonthlyBudgetForm(request.POST or None, user=request.user, instance=budget)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Plano mensal atualizado.")
        query = urlencode({"mes": budget.month, "ano": budget.year})
        return redirect(f"{reverse('budget_list')}?{query}")
    return render(request, "dashboard/budget_form.html", {"form": form, "editing": True, "has_categories": True})


@login_required
@require_POST
def budget_delete(request, budget_id):
    today = timezone.localdate()
    budget = get_object_or_404(MonthlyBudget, user=request.user, pk=budget_id)
    query = urlencode({"mes": budget.month, "ano": budget.year})
    if (budget.year, budget.month) < (today.year, today.month):
        messages.error(request, "Orçamentos de meses encerrados ficam bloqueados para preservar o histórico.")
    else:
        budget.delete()
        messages.success(request, "Plano mensal removido.")
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
def budget_recurrence_list(request):
    today = timezone.localdate()
    rules = MonthlyBudgetRecurrence.objects.filter(user=request.user).select_related("category")
    rows = []
    for rule in rules:
        start = (rule.start_year, rule.start_month)
        end = (rule.end_year, rule.end_month) if rule.end_year and rule.end_month else None
        if start > (today.year, today.month):
            state = "Futura"
            can_stop = True
        elif end and end < (today.year, today.month):
            state = "Encerrada"
            can_stop = False
        else:
            state = "Ativa"
            can_stop = True
        rows.append({"rule": rule, "state": state, "can_stop": can_stop})
    return render(request, "dashboard/budget_recurrences.html", {"rows": rows})


def _mark_purchase_realized(request, purchase):
    """Marca compra parcelada (e parcelas não canceladas) como realizada, com auditoria."""
    before = card_purchase_snapshot(purchase)
    rows = list(purchase.installments.select_for_update().exclude(status=CardTransaction.Status.CANCELLED))
    purchase.status = CardPurchase.Status.CONFIRMED
    purchase.save(update_fields=["status", "updated_at"])
    for row in rows:
        if row.status == CardTransaction.Status.CONFIRMED:
            continue
        row_before = card_transaction_snapshot(row)
        row.status = CardTransaction.Status.CONFIRMED
        row.save(update_fields=["status", "updated_at"])
        CardTransactionAudit.objects.create(
            user=request.user,
            transaction=row,
            action=CardTransactionAudit.Action.UPDATED,
            before=row_before,
            after=card_transaction_snapshot(row),
        )
    CardPurchaseAudit.objects.create(
        user=request.user,
        purchase=purchase,
        action=CardPurchaseAudit.Action.UPDATED,
        before=before,
        after=card_purchase_snapshot(purchase),
    )


def _mark_purchase_planned(request, purchase):
    """Reverte compra parcelada (e parcelas não canceladas) para prevista, com auditoria."""
    before = card_purchase_snapshot(purchase)
    rows = list(purchase.installments.select_for_update().exclude(status=CardTransaction.Status.CANCELLED))
    purchase.status = CardPurchase.Status.PLANNED
    purchase.save(update_fields=["status", "updated_at"])
    for row in rows:
        if row.status == CardTransaction.Status.PLANNED:
            continue
        row_before = card_transaction_snapshot(row)
        row.status = CardTransaction.Status.PLANNED
        row.save(update_fields=["status", "updated_at"])
        CardTransactionAudit.objects.create(
            user=request.user,
            transaction=row,
            action=CardTransactionAudit.Action.UPDATED,
            before=row_before,
            after=card_transaction_snapshot(row),
        )
    CardPurchaseAudit.objects.create(
        user=request.user,
        purchase=purchase,
        action=CardPurchaseAudit.Action.UPDATED,
        before=before,
        after=card_purchase_snapshot(purchase),
    )


def _purchase_has_closed_invoice(purchase):
    return purchase.installments.filter(
        invoice_lines__invoice__is_cancelled=False,
        invoice_lines__invoice__payment__is_cancelled=False,
    ).exists()


@login_required
@require_POST
def budget_launch_card_purchase(request, purchase_id):
    """Botão 'Lançar realizado' do orçamento para despesa que vai no cartão:
    marca a compra prevista (e suas parcelas) como realizada, sem criar
    movimentação bancária duplicada."""
    purchase = get_object_or_404(
        CardPurchase, user=request.user, pk=purchase_id, status=CardPurchase.Status.PLANNED
    )
    query = urlencode({"mes": purchase.purchase_date.month, "ano": purchase.purchase_date.year})
    if _purchase_plan_is_locked(purchase):
        messages.error(request, "Esta compra tem parcelas em fatura fechada e não pode ser realizada por aqui.")
        return redirect(f"{reverse('budget_list')}?{query}")
    with transaction.atomic():
        _mark_purchase_realized(request, purchase)
    messages.success(request, f"Compra “{purchase.description}” marcada como realizada no cartão.")
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
@require_POST
def budget_launch_account_movement(request):
    """Confirmação do botão 'Lançar realizado' do orçamento para despesa de
    conta: grava a movimentação já realizada, sem abrir o formulário completo."""
    category = get_object_or_404(Category, user=request.user, pk=request.POST.get("category", ""))
    account = get_object_or_404(FinancialAccount, user=request.user, pk=request.POST.get("account", ""))
    try:
        month = int(request.POST.get("budget_month", ""))
        year = int(request.POST.get("budget_year", ""))
        amount = Decimal(request.POST.get("amount", ""))
        competence = date.fromisoformat(request.POST.get("competence_date", ""))
    except Exception:
        messages.error(request, "Confira os dados e tente de novo.")
        return redirect("budget_list")
    query = urlencode({"mes": month, "ano": year})
    if amount <= 0 or (competence.year, competence.month) != (year, month):
        messages.error(request, "Valor e data precisam estar dentro do mês do orçamento.")
        return redirect(f"{reverse('budget_list')}?{query}")
    description = " ".join(request.POST.get("description", "").split())[:240] or category.name
    movement_type = (
        FinancialMovement.MovementType.INCOME if category.kind == Category.Kind.INCOME
        else FinancialMovement.MovementType.EXPENSE
    )
    with transaction.atomic():
        movement = FinancialMovement.objects.create(
            user=request.user,
            description=description,
            amount=amount,
            movement_type=movement_type,
            status=FinancialMovement.Status.CONFIRMED,
            competence_date=competence,
            settlement_date=competence,
            account=account,
            category=category,
            external_source="budget_launch",
            external_reference=f"{category.pk}:{year}-{month}:{account.pk}",
        )
        FinancialMovementAudit.objects.create(
            user=request.user,
            movement=movement,
            action=FinancialMovementAudit.Action.CREATED,
            after=movement_snapshot(movement),
        )
    messages.success(
        request,
        f"Lançamento realizado registrado na conta {account.name}: {description}.",
    )
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
@require_POST
def budget_launch_realized(request):
    """Modal unificado do 'Lançar realizado': o destino escolhido no modal
    (conta ou cartão) decide se grava movimentação bancária ou se marca/cria
    a compra no cartão — nunca os dois."""
    category = get_object_or_404(Category, user=request.user, pk=request.POST.get("category", ""))
    try:
        month = int(request.POST.get("budget_month", ""))
        year = int(request.POST.get("budget_year", ""))
        amount = Decimal(request.POST.get("amount", ""))
        competence = date.fromisoformat(request.POST.get("competence_date", ""))
    except Exception:
        messages.error(request, "Confira os dados e tente de novo.")
        return redirect("budget_list")
    query = urlencode({"mes": month, "ano": year})
    if amount <= 0 or (competence.year, competence.month) != (year, month):
        messages.error(request, "Valor e data precisam estar dentro do mês do orçamento.")
        return redirect(f"{reverse('budget_list')}?{query}")
    if category.kind != Category.Kind.EXPENSE:
        messages.error(request, "O lançamento realizado pelo orçamento vale para categorias de despesa.")
        return redirect(f"{reverse('budget_list')}?{query}")
    description = " ".join(request.POST.get("description", "").split())[:240] or category.name
    dest_type, _, dest_id = request.POST.get("destination", "").partition(":")
    purchase_id = request.POST.get("purchase_id", "")
    transaction_id = request.POST.get("transaction_id", "")

    if dest_type == "account":
        account = get_object_or_404(FinancialAccount, user=request.user, pk=dest_id)
        external_reference = f"{category.pk}:{year}-{month}:{account.pk}"
        already = FinancialMovement.objects.filter(
            user=request.user, external_source="budget_launch",
            external_reference=external_reference, status=FinancialMovement.Status.CONFIRMED,
        ).exists()
        if already:
            messages.error(request, "Este lançamento já está como realizado nesta conta neste mês.")
            return redirect(f"{reverse('budget_list')}?{query}")
        with transaction.atomic():
            movement = FinancialMovement.objects.create(
                user=request.user, description=description, amount=amount,
                movement_type=FinancialMovement.MovementType.EXPENSE,
                status=FinancialMovement.Status.CONFIRMED,
                competence_date=competence, settlement_date=competence,
                account=account, category=category,
                external_source="budget_launch", external_reference=external_reference,
            )
            FinancialMovementAudit.objects.create(
                user=request.user, movement=movement,
                action=FinancialMovementAudit.Action.CREATED,
                after=movement_snapshot(movement),
            )
        messages.success(request, f"Lançamento realizado registrado na conta {account.name}: {description}.")
        return redirect(f"{reverse('budget_list')}?{query}")

    if dest_type != "card":
        messages.error(request, "Escolha onde este lançamento vai aparecer como realizado (conta ou cartão).")
        return redirect(f"{reverse('budget_list')}?{query}")
    card = get_object_or_404(
        PaymentCard, user=request.user, pk=dest_id,
        card_type=PaymentCard.CardType.CREDIT, is_active=True,
    )
    today = timezone.localdate()
    future_month = (competence.year, competence.month) > (today.year, today.month)
    status = CardPurchase.Status.PLANNED if future_month else CardPurchase.Status.CONFIRMED

    if purchase_id:
        purchase = get_object_or_404(
            CardPurchase, user=request.user, pk=purchase_id, status=CardPurchase.Status.PLANNED,
        )
        if _purchase_plan_is_locked(purchase):
            messages.error(request, "Esta compra tem parcelas em fatura fechada e não pode ser realizada por aqui.")
            return redirect(f"{reverse('budget_list')}?{query}")
        # Destino trocado no modal: a compra é movida para o cartão escolhido
        # (tratado no bloco atômico abaixo), nunca duplicada.
    else:
        purchase = None

    if purchase is not None:
        with transaction.atomic():
            if purchase.card_id != card.pk:
                move_before = card_purchase_snapshot(purchase)
                purchase.card = card
                purchase.save(update_fields=["card", "updated_at"])
                for row in purchase.installments.exclude(status=CardTransaction.Status.CANCELLED):
                    if row.card_id == card.pk:
                        continue
                    row_before = card_transaction_snapshot(row)
                    row.card = card
                    row.save(update_fields=["card", "updated_at"])
                    CardTransactionAudit.objects.create(
                        user=request.user, transaction=row, action=CardTransactionAudit.Action.UPDATED,
                        before=row_before, after=card_transaction_snapshot(row),
                    )
                CardPurchaseAudit.objects.create(
                    user=request.user, purchase=purchase, action=CardPurchaseAudit.Action.UPDATED,
                    before=move_before, after=card_purchase_snapshot(purchase),
                )
                purchase.refresh_from_db()
            if purchase.installment_count == 1:
                tx = purchase.installments.filter(status=CardTransaction.Status.PLANNED).first()
                purchase.description = description
                purchase.total_amount = amount
                purchase.purchase_date = competence
                purchase.save(update_fields=["description", "total_amount", "purchase_date", "updated_at"])
                if tx is not None:
                    tx_before = card_transaction_snapshot(tx)
                    tx.description = description
                    tx.amount = amount
                    tx.purchase_date = competence
                    tx.save(update_fields=["description", "amount", "purchase_date", "updated_at"])
                # _mark_purchase_realized registra as auditorias finais.
                purchase.refresh_from_db()
                _mark_purchase_realized(request, purchase)
            else:
                _mark_purchase_realized(request, purchase)
        messages.success(request, f"Compra realizada no cartão {card.name}: {description}.")
        return redirect(f"{reverse('budget_list')}?{query}")

    if transaction_id:
        tx = get_object_or_404(
            CardTransaction, user=request.user, pk=transaction_id,
            status=CardTransaction.Status.PLANNED, purchase_plan__isnull=True,
        )
        if True:
            # Destino trocado no modal: a compra avulsa é movida para o cartão escolhido.
            locked = CardInvoice.objects.filter(
                user=request.user, card_id=tx.card_id, is_cancelled=False,
                period_start__lte=tx.purchase_date, closing_date__gte=tx.purchase_date,
            ).exists()
            if locked:
                messages.error(request, "Esta compra pertence a uma fatura fechada e não pode ser realizada por aqui.")
                return redirect(f"{reverse('budget_list')}?{query}")
            with transaction.atomic():
                before = card_transaction_snapshot(tx)
                tx.card = card
                tx.description = description
                tx.amount = amount
                tx.purchase_date = competence
                tx.status = CardTransaction.Status.CONFIRMED
                tx.save(update_fields=["card", "description", "amount", "purchase_date", "status", "updated_at"])
                CardTransactionAudit.objects.create(
                    user=request.user, transaction=tx, action=CardTransactionAudit.Action.UPDATED,
                    before=before, after=card_transaction_snapshot(tx),
                )
            messages.success(request, f"Compra realizada no cartão {card.name}: {description}.")
            return redirect(f"{reverse('budget_list')}?{query}")

    with transaction.atomic():
        new_purchase = CardPurchase.objects.create(
            user=request.user, card=card, category=category, description=description,
            total_amount=amount, purchase_date=competence, installment_count=1, status=status,
        )
        new_tx = CardTransaction.objects.create(
            user=request.user, purchase_plan=new_purchase, card=card, category=category,
            description=description, amount=amount, purchase_date=competence,
            installment_number=1, installment_count=1, status=status,
        )
        CardTransactionAudit.objects.create(
            user=request.user, transaction=new_tx, action=CardTransactionAudit.Action.CREATED,
            after=card_transaction_snapshot(new_tx),
        )
        CardPurchaseAudit.objects.create(
            user=request.user, purchase=new_purchase, action=CardPurchaseAudit.Action.CREATED,
            after=card_purchase_snapshot(new_purchase),
        )
    messages.success(request, f"Compra realizada no cartão {card.name}: {description}.")
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
@require_POST
def budget_revert_card_purchase(request, purchase_id):
    """Desmarcar realizado (cartão parcelado): compra e parcelas voltam a previstas."""
    purchase = get_object_or_404(
        CardPurchase, user=request.user, pk=purchase_id, status=CardPurchase.Status.CONFIRMED
    )
    query = urlencode({"mes": purchase.purchase_date.month, "ano": purchase.purchase_date.year})
    if _purchase_has_closed_invoice(purchase):
        messages.error(request, "Esta compra está em fatura fechada/paga e não pode voltar para prevista por aqui.")
        return redirect(f"{reverse('budget_list')}?{query}")
    with transaction.atomic():
        _mark_purchase_planned(request, purchase)
    messages.success(request, f"Compra “{purchase.description}” voltou para prevista no cartão {purchase.card.name}.")
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
@require_POST
def budget_revert_card_transaction(request, transaction_id):
    tx = get_object_or_404(
        CardTransaction, user=request.user, pk=transaction_id,
        status=CardTransaction.Status.CONFIRMED, purchase_plan__isnull=True,
    )
    query = urlencode({"mes": tx.purchase_date.month, "ano": tx.purchase_date.year})
    if tx.invoice_lines.filter(invoice__is_cancelled=False).exists():
        messages.error(request, "Esta compra está em fatura fechada e não pode voltar para prevista por aqui.")
        return redirect(f"{reverse('budget_list')}?{query}")
    with transaction.atomic():
        before = card_transaction_snapshot(tx)
        tx.status = CardTransaction.Status.PLANNED
        tx.save(update_fields=["status", "updated_at"])
        CardTransactionAudit.objects.create(
            user=request.user, transaction=tx, action=CardTransactionAudit.Action.UPDATED,
            before=before, after=card_transaction_snapshot(tx),
        )
    messages.success(request, f"Compra “{tx.description}” voltou para prevista no cartão {tx.card.name}.")
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
@require_POST
def budget_revert_account_movement(request, movement_id):
    """Desmarcar realizado (conta): movimentação lançada pelo orçamento volta a prevista."""
    movement = get_object_or_404(
        FinancialMovement, user=request.user, pk=movement_id,
        external_source="budget_launch", status=FinancialMovement.Status.CONFIRMED,
    )
    query = urlencode({"mes": movement.competence_date.month, "ano": movement.competence_date.year})
    with transaction.atomic():
        before = movement_snapshot(movement)
        movement.status = FinancialMovement.Status.PLANNED
        movement.settlement_date = None
        movement.save(update_fields=["status", "settlement_date", "updated_at"])
        FinancialMovementAudit.objects.create(
            user=request.user, movement=movement, action=FinancialMovementAudit.Action.UPDATED,
            before=before, after=movement_snapshot(movement),
        )
    messages.success(request, f"Lançamento “{movement.description}” voltou para previsto.")
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
@require_POST
def budget_launch_card_transaction(request, transaction_id):
    """Compra avulsa prevista (sem parcelamento) marcada como realizada pelo
    botão do orçamento, com auditoria e mesma trava de fatura fechada."""
    tx = get_object_or_404(
        CardTransaction, user=request.user, pk=transaction_id,
        status=CardTransaction.Status.PLANNED, purchase_plan__isnull=True,
    )
    query = urlencode({"mes": tx.purchase_date.month, "ano": tx.purchase_date.year})
    locked = CardInvoice.objects.filter(
        user=request.user, card_id=tx.card_id, is_cancelled=False,
        period_start__lte=tx.purchase_date, closing_date__gte=tx.purchase_date,
    ).exists()
    if locked:
        messages.error(request, "Esta compra pertence a uma fatura fechada e não pode ser realizada por aqui.")
        return redirect(f"{reverse('budget_list')}?{query}")
    with transaction.atomic():
        before = card_transaction_snapshot(tx)
        tx.status = CardTransaction.Status.CONFIRMED
        tx.save(update_fields=["status", "updated_at"])
        CardTransactionAudit.objects.create(
            user=request.user, transaction=tx, action=CardTransactionAudit.Action.UPDATED,
            before=before, after=card_transaction_snapshot(tx),
        )
    messages.success(request, f"Compra “{tx.description}” marcada como realizada no cartão.")
    return redirect(f"{reverse('budget_list')}?{query}")


@login_required
def budget_recurrence_create(request):
    form = MonthlyBudgetRecurrenceForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        rule = form.save(commit=False)
        rule.user = request.user
        rule.save()
        messages.success(request, "Recorrência mensal criada.")
        query = urlencode({"mes": rule.start_month, "ano": rule.start_year})
        return redirect(f"{reverse('budget_list')}?{query}")
    has_categories = Category.objects.filter(user=request.user, is_active=True).exists()
    return render(request, "dashboard/budget_recurrence_form.html", {"form": form, "has_categories": has_categories})


@login_required
@require_POST
def budget_recurrence_stop(request, recurrence_id):
    today = timezone.localdate()
    rule = get_object_or_404(MonthlyBudgetRecurrence, user=request.user, pk=recurrence_id)
    current = (today.year, today.month)
    start = (rule.start_year, rule.start_month)
    if start > current:
        rule.delete()
        messages.success(request, "Recorrência futura cancelada.")
    elif rule.end_year is None or (rule.end_year, rule.end_month) > current:
        rule.end_year, rule.end_month = current
        rule.save(update_fields=["end_year", "end_month"])
        messages.success(request, "Recorrência encerrada após o mês atual; o histórico foi preservado.")
    else:
        messages.info(request, "Essa recorrência já está encerrada.")
    return redirect("budget_recurrence_list")


def recurring_snapshot(recurring):
    return {
        "description": recurring.description,
        "type": recurring.get_movement_type_display(),
        "amount": format(recurring.amount, "f"),
        "account": recurring.account.name if recurring.account_id else None,
        "destination_account": recurring.destination_account.name if recurring.destination_account_id else None,
        "category": recurring.category.name if recurring.category_id else None,
        "day_of_month": recurring.day_of_month,
        "start_date": recurring.start_date.isoformat(),
        "end_date": recurring.end_date.isoformat() if recurring.end_date else None,
        "is_active": recurring.is_active,
        "note": recurring.note,
    }


@login_required
def recurring_list(request):
    today = timezone.localdate()
    year, month = _selected_period(request, today)
    rules = RecurringMovement.objects.filter(user=request.user).select_related(
        "account", "destination_account", "category"
    )
    rows = []
    for rule in rules:
        if not rule.is_active and rule.end_date and rule.end_date < today:
            state = "Encerrada"
        elif not rule.is_active:
            state = "Pausada"
        else:
            state = "Ativa"
        rows.append({
            "rule": rule,
            "state": state,
            "next_date": next_competence(rule, today) if rule.is_active else None,
            "generated_count": rule.generated_movements.count(),
        })
    month_labels = [
        "janeiro", "fevereiro", "março", "abril", "maio", "junho",
        "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
    ]
    return render(request, "dashboard/recurring_movements.html", {
        "rows": rows,
        "period_month": month,
        "period_year": year,
        "months": [(number, label.title()) for number, label in enumerate(month_labels, start=1)],
        "years": range(2025, max(today.year + 3, year + 1)),
    })


@login_required
def recurring_create(request):
    form = RecurringMovementForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            recurring = form.save(commit=False)
            recurring.user = request.user
            recurring.save()
            RecurringMovementAudit.objects.create(
                user=request.user,
                recurring=recurring,
                action=RecurringMovementAudit.Action.CREATED,
                after=recurring_snapshot(recurring),
            )
        messages.success(request, "Recorrência criada. Gere o próximo mês quando quiser criar a previsão.")
        return redirect("recurring_list")
    return render(request, "dashboard/recurring_movement_form.html", {"form": form, "editing": False})


@login_required
def recurring_edit(request, recurring_id):
    recurring = get_object_or_404(RecurringMovement, user=request.user, pk=recurring_id)
    form = RecurringMovementForm(request.POST or None, instance=recurring, user=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            before = recurring_snapshot(recurring)
            updated = form.save()
            RecurringMovementAudit.objects.create(
                user=request.user,
                recurring=updated,
                action=RecurringMovementAudit.Action.UPDATED,
                before=before,
                after=recurring_snapshot(updated),
            )
        messages.success(request, "Recorrência atualizada. Movimentos já gerados não são alterados.")
        return redirect("recurring_list")
    return render(request, "dashboard/recurring_movement_form.html", {"form": form, "editing": True, "recurring": recurring})


@login_required
@require_POST
def recurring_toggle(request, recurring_id):
    recurring = get_object_or_404(RecurringMovement, user=request.user, pk=recurring_id)
    with transaction.atomic():
        before = recurring_snapshot(recurring)
        recurring.is_active = not recurring.is_active
        recurring.save(update_fields=["is_active", "updated_at"])
        RecurringMovementAudit.objects.create(
            user=request.user,
            recurring=recurring,
            action=RecurringMovementAudit.Action.UPDATED,
            before=before,
            after=recurring_snapshot(recurring),
        )
    messages.success(request, "Recorrência reativada." if recurring.is_active else "Recorrência pausada.")
    return redirect("recurring_list")


@login_required
@require_POST
def recurring_stop(request, recurring_id):
    recurring = get_object_or_404(RecurringMovement, user=request.user, pk=recurring_id)
    with transaction.atomic():
        before = recurring_snapshot(recurring)
        stop_recurring(recurring, timezone.localdate())
        RecurringMovementAudit.objects.create(
            user=request.user,
            recurring=recurring,
            action=RecurringMovementAudit.Action.CANCELLED,
            before=before,
            after=recurring_snapshot(recurring),
        )
    messages.success(request, "Recorrência encerrada. Os movimentos já gerados foram preservados.")
    return redirect("recurring_list")


@login_required
@require_POST
def recurring_generate_next(request, recurring_id):
    recurring = get_object_or_404(RecurringMovement, user=request.user, pk=recurring_id)
    result = generate_next(recurring, timezone.localdate())
    if result["created"]:
        movement = result["created"][0]
        messages.success(
            request,
            f"Previsão gerada para {movement.competence_date.strftime('%d/%m/%Y')}: {movement.description}.",
        )
    else:
        reason = result["skipped"][0]["reason"] if result["skipped"] else "nada a gerar"
        messages.info(request, f"Nenhuma previsão gerada ({reason}).")
    return redirect("recurring_list")


@login_required
@require_POST
def recurring_generate_month(request):
    year, month = _selected_period(request, timezone.localdate())
    result = generate_for_month(request.user, year, month)
    created = len(result["created"])
    skipped = len(result["skipped"])
    messages.success(
        request,
        f"Geração de {month:02d}/{year}: {created} previsão(ões) criada(s), {skipped} ignorada(s).",
    )
    query = urlencode({"mes": month, "ano": year})
    return redirect(f"{reverse('recurring_list')}?{query}")


@login_required
def account_list(request):
    accounts = FinancialAccount.objects.filter(user=request.user)
    return render(request, "dashboard/accounts.html", {"accounts": accounts})


@login_required
def account_create(request):
    form = FinancialAccountForm(request.POST or None)
    form.instance.user = request.user
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            account = form.save()
            FinancialAccountAudit.objects.create(
                user=request.user, account=account,
                action=FinancialAccountAudit.Action.CREATED,
                after=_account_snapshot(account),
            )
        messages.success(request, "Conta cadastrada.")
        return redirect("account_list")
    return render(request, "dashboard/account_form.html", {"form": form, "is_edit": False})


@login_required
def account_edit(request, account_id):
    account = get_object_or_404(FinancialAccount, user=request.user, pk=account_id)
    before = _account_snapshot(account)
    form = FinancialAccountForm(request.POST or None, instance=account)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            account = form.save()
            FinancialAccountAudit.objects.create(
                user=request.user, account=account,
                action=FinancialAccountAudit.Action.UPDATED,
                before=before, after=_account_snapshot(account),
            )
        messages.success(request, "Conta atualizada.")
        return redirect("account_list")
    return render(request, "dashboard/account_form.html", {"form": form, "is_edit": True, "account": account})


@login_required
def account_history(request, account_id):
    account = get_object_or_404(FinancialAccount, user=request.user, pk=account_id)
    return render(request, "dashboard/account_history.html", {
        "account": account,
        "entries": account.audit_entries.filter(user=request.user),
    })


@login_required
@require_POST
def account_toggle(request, account_id):
    account = get_object_or_404(FinancialAccount, user=request.user, pk=account_id)
    if account.is_active and FinancialGoal.objects.filter(
        user=request.user, reserve_account=account, is_active=True
    ).exists():
        messages.error(request, "Esta conta é a caixinha de um objetivo ativo. Troque ou arquive o objetivo antes de desativá-la.")
        return redirect("account_list")
    if account.is_active and GoalContribution.objects.filter(
        user=request.user,
    ).filter(Q(source_account=account) | Q(goal__reserve_account=account)).filter(
        status=GoalContribution.Status.PLANNED,
        date__gte=timezone.localdate(),
    ).exists():
        messages.error(request, "Esta conta tem aportes ou retiradas planejados. Ajuste esses movimentos antes de desativá-la.")
        return redirect("account_list")
    if account.is_active and DebtPayment.objects.filter(
        user=request.user,
        account=account,
        status=DebtPayment.Status.PLANNED,
        date__gte=timezone.localdate(),
    ).exists():
        messages.error(request, "Esta conta tem pagamentos de dívida planejados. Ajuste ou cancele os pagamentos antes de desativá-la.")
        return redirect("account_list")
    before = _account_snapshot(account)
    account.is_active = not account.is_active
    with transaction.atomic():
        account.save(update_fields=["is_active", "updated_at"])
        FinancialAccountAudit.objects.create(
            user=request.user, account=account,
            action=FinancialAccountAudit.Action.STATUS_CHANGED,
            before=before, after=_account_snapshot(account),
        )
    messages.success(request, "Conta reativada." if account.is_active else "Conta desativada; o histórico foi preservado.")
    return redirect("account_list")


@login_required
def category_list(request):
    categories = Category.objects.filter(user=request.user).select_related("parent")
    return render(request, "dashboard/categories.html", {"categories": categories})


@login_required
def category_create(request):
    form = CategoryForm(request.POST or None, user=request.user)
    form.instance.user = request.user
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Categoria cadastrada.")
        return redirect("category_list")
    return render(request, "dashboard/category_form.html", {"form": form, "is_edit": False})


@login_required
def category_edit(request, category_id):
    category = get_object_or_404(Category, user=request.user, pk=category_id)
    form = CategoryForm(request.POST or None, user=request.user, instance=category)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Categoria atualizada.")
        return redirect("category_list")
    return render(request, "dashboard/category_form.html", {"form": form, "is_edit": True, "category": category})


@login_required
@require_POST
def category_toggle(request, category_id):
    category = get_object_or_404(Category, user=request.user, pk=category_id)
    category.is_active = not category.is_active
    category.save(update_fields=["is_active"])
    messages.success(request, "Categoria reativada." if category.is_active else "Categoria desativada; o histórico foi preservado.")
    return redirect("category_list")


@login_required
def payment_card_list(request):
    cards = list(PaymentCard.objects.filter(user=request.user).select_related("paying_account"))
    for card in cards:
        card.current_balance = prepaid_card_balance(card) if card.card_type == PaymentCard.CardType.PREPAID else None
    return render(request, "dashboard/cards.html", {"cards": cards})


@login_required
def payment_card_create(request):
    form = PaymentCardForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        card = form.save(commit=False)
        card.user = request.user
        card.save()
        messages.success(request, "Cartão cadastrado.")
        return redirect("payment_card_list")
    has_accounts = FinancialAccount.objects.filter(user=request.user, is_active=True).exists()
    return render(request, "dashboard/card_form.html", {"form": form, "has_accounts": has_accounts, "is_edit": False})


@login_required
def payment_card_edit(request, card_id):
    card = get_object_or_404(PaymentCard, user=request.user, pk=card_id)
    form = PaymentCardForm(request.POST or None, user=request.user, instance=card)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Cartão atualizado.")
        return redirect("payment_card_list")
    has_accounts = FinancialAccount.objects.filter(user=request.user, is_active=True).exists()
    return render(request, "dashboard/card_form.html", {"form": form, "has_accounts": has_accounts, "is_edit": True, "card": card})


@login_required
@require_POST
def payment_card_toggle(request, card_id):
    card = get_object_or_404(PaymentCard, user=request.user, pk=card_id)
    card.is_active = not card.is_active
    card.save(update_fields=["is_active", "updated_at"])
    messages.success(request, "Cartão reativado." if card.is_active else "Cartão desativado; o cadastro foi preservado.")
    return redirect("payment_card_list")


@login_required
def prepaid_card_entry_list(request):
    today = timezone.localdate()
    year, month = _selected_period(request, today)
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    entries = PrepaidCardEntry.objects.filter(
        user=request.user, event_date__gte=start, event_date__lt=end
    ).select_related("card", "account", "category")
    cards = list(PaymentCard.objects.filter(
        user=request.user, card_type=PaymentCard.CardType.PREPAID
    ).order_by("name"))
    for card in cards:
        card.current_balance = prepaid_card_balance(card)
    month_labels = [
        "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
        "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
    ]
    return render(request, "dashboard/prepaid_entries.html", {
        "entries": entries,
        "cards": cards,
        "period_year": year,
        "period_month": month,
        "period_label": f"{month:02d}/{year}",
        "months": list(enumerate(month_labels, start=1)),
        "years": range(2025, max(today.year + 3, year + 1)),
    })


@login_required
def prepaid_card_entry_create(request):
    today = timezone.localdate()
    initial = {"event_date": today, "status": PrepaidCardEntry.Status.CONFIRMED}
    if request.GET.get("cartao"):
        initial["card"] = request.GET["cartao"]
    form = PrepaidCardEntryForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        entry = form.save(commit=False)
        entry.user = request.user
        with transaction.atomic():
            entry.save()
            PrepaidCardEntryAudit.objects.create(
                user=request.user,
                entry=entry,
                action=PrepaidCardEntryAudit.Action.CREATED,
                after=prepaid_entry_snapshot(entry),
            )
        _prepaid_agreement = {
            PrepaidCardEntry.EntryType.OPENING: "Saldo inicial registrado.",
            PrepaidCardEntry.EntryType.LOAD: "Crédito/recarga registrado.",
            PrepaidCardEntry.EntryType.PURCHASE: "Compra registrada.",
        }
        messages.success(request, _prepaid_agreement.get(entry.entry_type, "Lançamento registrado."))
        query = urlencode({"mes": entry.event_date.month, "ano": entry.event_date.year})
        return redirect(f"{reverse('prepaid_entry_list')}?{query}")
    has_cards = PaymentCard.objects.filter(user=request.user, is_active=True, card_type=PaymentCard.CardType.PREPAID).exists()
    return render(request, "dashboard/prepaid_entry_form.html", {"form": form, "editing": False, "has_cards": has_cards})


@login_required
def prepaid_card_entry_edit(request, entry_id):
    entry = get_object_or_404(
        PrepaidCardEntry.objects.filter(user=request.user).exclude(status=PrepaidCardEntry.Status.CANCELLED),
        pk=entry_id,
    )
    before = prepaid_entry_snapshot(entry)
    form = PrepaidCardEntryForm(request.POST or None, user=request.user, instance=entry)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            entry = form.save(commit=False)
            entry.user = request.user
            entry.save()
            PrepaidCardEntryAudit.objects.create(
                user=request.user,
                entry=entry,
                action=PrepaidCardEntryAudit.Action.UPDATED,
                before=before,
                after=prepaid_entry_snapshot(entry),
            )
        messages.success(request, "Lançamento do cartão pré-pago atualizado.")
        query = urlencode({"mes": entry.event_date.month, "ano": entry.event_date.year})
        return redirect(f"{reverse('prepaid_entry_list')}?{query}")
    return render(request, "dashboard/prepaid_entry_form.html", {"form": form, "editing": True, "entry": entry, "has_cards": True})


@login_required
@require_POST
def prepaid_card_entry_cancel(request, entry_id):
    with transaction.atomic():
        entry = get_object_or_404(
            PrepaidCardEntry.objects.select_for_update().filter(user=request.user).exclude(status=PrepaidCardEntry.Status.CANCELLED),
            pk=entry_id,
        )
        before = prepaid_entry_snapshot(entry)
        entry.status = PrepaidCardEntry.Status.CANCELLED
        entry.save(update_fields=["status", "updated_at"])
        PrepaidCardEntryAudit.objects.create(
            user=request.user,
            entry=entry,
            action=PrepaidCardEntryAudit.Action.CANCELLED,
            before=before,
            after=prepaid_entry_snapshot(entry),
        )
    messages.success(request, "Lançamento cancelado; o histórico foi preservado.")
    query = urlencode({"mes": entry.event_date.month, "ano": entry.event_date.year})
    return redirect(f"{reverse('prepaid_entry_list')}?{query}")


@login_required
def prepaid_card_entry_history(request, entry_id):
    entry = get_object_or_404(PrepaidCardEntry, user=request.user, pk=entry_id)
    return render(request, "dashboard/prepaid_entry_history.html", {
        "entry": entry,
        "entries": entry.audit_entries.filter(user=request.user),
    })


@login_required
def csv_import_list(request):
    batches = CsvImportBatch.objects.filter(user=request.user).select_related("account")
    return render(request, "dashboard/csv_imports.html", {"batches": batches})


@login_required
def csv_import_rule_list(request):
    rules = CsvImportCategoryRule.objects.filter(user=request.user).select_related("category", "category__parent")
    return render(request, "dashboard/csv_import_rules.html", {"rules": rules})


@login_required
def csv_import_rule_create(request):
    form = CsvImportCategoryRuleForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Regra de categoria salva.")
        return redirect("csv_import_rule_list")
    return render(request, "dashboard/csv_import_rule_form.html", {"form": form, "title": "Nova regra de categoria"})


@login_required
def csv_import_rule_edit(request, rule_id):
    rule = get_object_or_404(CsvImportCategoryRule, user=request.user, pk=rule_id)
    form = CsvImportCategoryRuleForm(request.POST or None, instance=rule, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Regra atualizada.")
        return redirect("csv_import_rule_list")
    return render(request, "dashboard/csv_import_rule_form.html", {"form": form, "title": "Editar regra de categoria"})


@login_required
@require_POST
def csv_import_rule_delete(request, rule_id):
    rule = get_object_or_404(CsvImportCategoryRule, user=request.user, pk=rule_id)
    rule.delete()
    messages.success(request, "Regra removida da memória de importação.")
    return redirect("csv_import_rule_list")


@login_required
def csv_import_create(request):
    form = CsvImportUploadForm(request.POST or None, request.FILES or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        uploaded = form.cleaned_data["file"]
        raw = uploaded.read(1_000_001)
        if len(raw) > 1_000_000:
            form.add_error("file", "O arquivo deve ter até 1 MB.")
        else:
            try:
                extension = os.path.splitext(uploaded.name)[1].lower()
                if extension in {".ofx", ".qfx"}:
                    headers, rows = _read_ofx(raw)
                    delimiter = ""
                    header_row_number = 1
                    file_format = CsvImportBatch.FileFormat.OFX
                else:
                    delimiter, headers, rows, header_row_number = _read_csv(raw, form.cleaned_data["delimiter"])
                    file_format = CsvImportBatch.FileFormat.CSV
            except ValueError as exc:
                form.add_error("file", str(exc))
            else:
                batch = CsvImportBatch.objects.create(
                    user=request.user,
                    account=form.cleaned_data["account"],
                    file_name=os.path.basename(uploaded.name)[:255],
                    file_format=file_format,
                    delimiter=delimiter,
                    header_row_number=header_row_number,
                    headers=headers,
                    rows=rows,
                    row_count=len(rows),
                )
                messages.success(request, f"Arquivo lido: {len(rows)} linha(s). Revise o mapeamento antes de importar.")
                return redirect("csv_import_map", batch_id=batch.pk)
    return render(request, "dashboard/csv_import_upload.html", {"form": form})


@login_required
def csv_import_map(request, batch_id):
    batch = get_object_or_404(CsvImportBatch.objects.select_related("account"), user=request.user, pk=batch_id)
    form = CsvImportMappingForm(request.POST or None, user=request.user, batch=batch, initial=batch.mapping or None)
    if request.method == "POST":
        if batch.status in {CsvImportBatch.Status.IMPORTED, CsvImportBatch.Status.UNDONE}:
            messages.error(request, "Este lote já foi importado e não pode ser alterado.")
            return redirect("csv_import_map", batch_id=batch.pk)
        if form.is_valid():
            batch.mapping = {key: value for key, value in form.cleaned_data.items()}
            batch.status = CsvImportBatch.Status.MAPPED
            batch.save(update_fields=["mapping", "status"])
            return redirect("csv_import_map", batch_id=batch.pk)
    preview = _preview_csv_batch(batch) if batch.mapping and batch.status in {CsvImportBatch.Status.MAPPED, CsvImportBatch.Status.IMPORTED, CsvImportBatch.Status.UNDONE} else None
    target_card = None
    if _batch_is_card_import(batch) and batch.mapping.get("target_card_id"):
        target_card = PaymentCard.objects.filter(user=request.user, pk=batch.mapping["target_card_id"]).first()
    return render(request, "dashboard/csv_import_map.html", {
        "batch": batch,
        "form": form,
        "preview": preview,
        "is_imported": batch.status in {CsvImportBatch.Status.IMPORTED, CsvImportBatch.Status.UNDONE},
        "is_card_import": _batch_is_card_import(batch),
        "target_card": target_card,
        "bulk_categories": Category.objects.filter(user=request.user, is_active=True).order_by("kind", "name"),
        "category_rule_count": CsvImportCategoryRule.objects.filter(user=request.user).count(),
    })


@login_required
@require_POST
def csv_import_commit(request, batch_id):
    selected = set()
    for raw_index in request.POST.getlist("selected_rows"):
        try:
            selected.add(int(raw_index))
        except (TypeError, ValueError):
            continue
    with transaction.atomic():
        batch = get_object_or_404(
            CsvImportBatch.objects.select_for_update().select_related("account"),
            user=request.user,
            pk=batch_id,
            status=CsvImportBatch.Status.MAPPED,
        )
        preview = _preview_csv_batch(batch)
        is_card_import = _batch_is_card_import(batch)
        target_card = None
        if is_card_import:
            target_card = PaymentCard.objects.filter(
                user=request.user,
                pk=batch.mapping.get("target_card_id", ""),
                is_active=True,
                card_type=PaymentCard.CardType.CREDIT,
            ).first()
            if target_card is None:
                messages.error(request, "Selecione o cartão de destino para importar este extrato de fatura.")
                return redirect("csv_import_map", batch_id=batch.pk)
        eligible = {
            row["index"]: row
            for row in preview
            if row["valid"] and not row["duplicate"] and (not is_card_import or row["movement_type"] == FinancialMovement.MovementType.EXPENSE)
        }
        if not selected.intersection(eligible):
            messages.error(request, "Selecione ao menos uma linha válida e sem duplicidade para importar.")
            return redirect("csv_import_map", batch_id=batch.pk)

        for index in sorted(selected.intersection(eligible)):
            row = eligible[index]
            category_field = f"category_{index}"
            category_id = (request.POST.get(category_field) or "").strip()
            category = None if category_field in request.POST else row.get("category")
            if category_id:
                category = Category.objects.filter(
                    user=request.user,
                    is_active=True,
                    kind=row["category_kind"],
                    pk=category_id,
                ).first()
                if category is None:
                    messages.error(request, "Uma categoria selecionada não é válida para esta linha. Nenhuma linha foi importada.")
                    return redirect("csv_import_map", batch_id=batch.pk)
            if is_card_import and category is None:
                messages.error(request, "As linhas de fatura de cartão precisam de categoria. Nenhuma linha foi importada.")
                return redirect("csv_import_map", batch_id=batch.pk)
            row["selected_category"] = category

        imported_count = 0
        imported_indexes = set()
        imported_refs = []
        imported_card_ids = []
        for index in sorted(selected.intersection(eligible)):
            row = eligible[index]
            if is_card_import:
                transaction_item = CardTransaction.objects.create(
                    user=request.user,
                    card=target_card,
                    category=row["selected_category"],
                    description=row["description"],
                    amount=row["amount"],
                    purchase_date=row["date"],
                    installment_number=1,
                    installment_count=1,
                    status=CardTransaction.Status.CONFIRMED if row["date"] <= timezone.localdate() else CardTransaction.Status.PLANNED,
                )
                CardTransactionAudit.objects.create(
                    user=request.user,
                    transaction=transaction_item,
                    action=CardTransactionAudit.Action.CREATED,
                    after=card_transaction_snapshot(transaction_item),
                )
                imported_card_ids.append(str(transaction_item.pk))
                imported_indexes.add(index)
                imported_count += 1
                continue
            movement, created = FinancialMovement.objects.get_or_create(
                user=request.user,
                external_source=CSV_IMPORT_SOURCE,
                external_reference=row["external_reference"],
                defaults={
                    "description": row["description"],
                    "normalized_description": row["normalized_description"],
                    "original_description": row["description"],
                    "amount": row["amount"],
                    "currency": "BRL",
                    "movement_type": row["movement_type"],
                    "status": FinancialMovement.Status.CONFIRMED,
                    "source": FinancialMovement.Source.IMPORT,
                    "competence_date": row["date"],
                    "settlement_date": row["date"],
                    "account": batch.account,
                    "category": row.get("selected_category"),
                },
            )
            if created:
                FinancialMovementAudit.objects.create(
                    user=request.user,
                    movement=movement,
                    action=FinancialMovementAudit.Action.CREATED,
                    after=movement_snapshot(movement),
                )
                imported_refs.append(row["external_reference"])
                imported_indexes.add(index)
                imported_count += 1

        learned = {}
        for index in sorted(imported_indexes):
            row = eligible[index]
            key = (row["category_kind"], row["category_rule_key"])
            learned.setdefault(key, set()).add(str(row["selected_category"].pk) if row.get("selected_category") else "")
        for (kind, description_key), category_ids in learned.items():
            if len(category_ids) == 1 and "" in category_ids:
                CsvImportCategoryRule.objects.filter(user=request.user, kind=kind, description_key=description_key).delete()
            elif len(category_ids) == 1:
                category_id = next(iter(category_ids))
                rule, created = CsvImportCategoryRule.objects.get_or_create(
                    user=request.user,
                    kind=kind,
                    description_key=description_key,
                    defaults={"category_id": category_id, "use_count": 1, "last_used_at": timezone.now()},
                )
                if not created:
                    rule.category_id = category_id
                    rule.use_count += 1
                    rule.last_used_at = timezone.now()
                    rule.save(update_fields=["category", "use_count", "last_used_at", "updated_at"])
            else:
                CsvImportCategoryRule.objects.filter(user=request.user, kind=kind, description_key=description_key).delete()
        outcomes = {}
        for row in preview:
            index = row["index"]
            if index in imported_indexes:
                selected_category = row.get("selected_category")
                outcomes[str(index)] = {
                    "outcome": "importada",
                    "reason": "",
                    "category": selected_category.name if selected_category else "",
                }
            elif not row["valid"]:
                outcomes[str(index)] = {"outcome": "ignorada", "reason": row["error"]}
            elif row["duplicate"]:
                outcomes[str(index)] = {"outcome": "ignorada", "reason": row.get("duplicate_reason") or "duplicidade"}
            elif is_card_import and row["movement_type"] != FinancialMovement.MovementType.EXPENSE:
                outcomes[str(index)] = {"outcome": "ignorada", "reason": "pagamento ou estorno da fatura"}
            elif index not in selected:
                outcomes[str(index)] = {"outcome": "ignorada", "reason": "não selecionada"}
            else:
                outcomes[str(index)] = {"outcome": "ignorada", "reason": "já importada anteriormente"}
        new_mapping = dict(batch.mapping)
        new_mapping.update({
            "outcomes": outcomes,
            "imported_external_references": imported_refs,
            "imported_card_transaction_ids": imported_card_ids,
            "report_generated_at": timezone.now().isoformat(),
        })
        batch.mapping = new_mapping
        batch.status = CsvImportBatch.Status.IMPORTED
        batch.imported_count = imported_count
        batch.duplicate_count = sum(1 for row in preview if row["valid"] and row["duplicate"])
        batch.skipped_count = batch.row_count - imported_count
        batch.imported_at = timezone.now()
        batch.save(update_fields=["mapping", "status", "imported_count", "duplicate_count", "skipped_count", "imported_at"])
    if is_card_import:
        messages.success(request, f"Importação concluída: {imported_count} compra(s) de cartão criada(s); linhas não selecionadas, inválidas ou duplicadas foram ignoradas.")
    else:
        messages.success(request, f"Importação concluída: {imported_count} movimentação(ões) criada(s); linhas não selecionadas, inválidas ou duplicadas foram ignoradas.")
    return redirect("csv_import_list")


@login_required
@require_POST
def csv_import_bulk_category(request, batch_id):
    batch = get_object_or_404(CsvImportBatch, user=request.user, pk=batch_id)
    if batch.status != CsvImportBatch.Status.MAPPED:
        messages.error(request, "Somente lotes mapeados podem receber edição em lote.")
        return redirect("csv_import_map", batch_id=batch.pk)
    mapping = dict(batch.mapping or {})
    if request.POST.get("action") == "clear":
        mapping["category_overrides"] = {}
        batch.mapping = mapping
        batch.save(update_fields=["mapping"])
        messages.success(request, "Aplicações de categoria em lote removidas.")
        return redirect("csv_import_map", batch_id=batch.pk)
    try:
        category = Category.objects.filter(
            user=request.user, is_active=True, pk=request.POST.get("bulk_category", "")
        ).first()
    except (ValidationError, ValueError):
        category = None
    if category is None:
        messages.error(request, "Selecione uma categoria válida para aplicar em lote.")
        return redirect("csv_import_map", batch_id=batch.pk)
    preview = _preview_csv_batch(batch)
    overrides = dict(mapping.get("category_overrides") or {})
    applied = 0
    for row in preview:
        if row["valid"] and not row["duplicate"] and row.get("category") is None and category.kind == row["category_kind"]:
            overrides[str(row["index"])] = str(category.pk)
            applied += 1
    mapping["category_overrides"] = overrides
    batch.mapping = mapping
    batch.save(update_fields=["mapping"])
    messages.success(request, f"Categoria aplicada em lote a {applied} linha(s) sem categoria.")
    return redirect("csv_import_map", batch_id=batch.pk)


@login_required
@require_POST
def csv_import_undo(request, batch_id):
    with transaction.atomic():
        batch = get_object_or_404(
            CsvImportBatch.objects.select_for_update(),
            user=request.user,
            pk=batch_id,
        )
        if batch.status != CsvImportBatch.Status.IMPORTED:
            messages.error(request, "Somente um lote importado pode ser desfeito.")
            return redirect("csv_import_list")
        mapping = dict(batch.mapping or {})
        refs = mapping.get("imported_external_references") or []
        card_ids = mapping.get("imported_card_transaction_ids") or []
        if not refs and not card_ids:
            messages.error(request, "Este lote foi importado antes do recurso de desfazer e não guarda as referências das linhas.")
            return redirect("csv_import_map", batch_id=batch.pk)

        cancelled_movements = 0
        movements = FinancialMovement.objects.filter(
            user=request.user,
            external_source=CSV_IMPORT_SOURCE,
            external_reference__in=refs,
        ).exclude(status=FinancialMovement.Status.CANCELLED).select_for_update()
        for movement in movements:
            before = movement_snapshot(movement)
            movement.status = FinancialMovement.Status.CANCELLED
            movement.save(update_fields=["status", "updated_at"])
            FinancialMovementAudit.objects.create(
                user=request.user,
                movement=movement,
                action=FinancialMovementAudit.Action.UPDATED,
                before=before,
                after=movement_snapshot(movement),
            )
            cancelled_movements += 1

        cancelled_cards = 0
        locked_cards = 0
        for card_id in card_ids:
            transaction_item = CardTransaction.objects.filter(user=request.user, pk=card_id).first()
            if transaction_item is None or transaction_item.status == CardTransaction.Status.CANCELLED:
                continue
            if CardInvoice.objects.filter(
                user=request.user,
                card=transaction_item.card,
                is_cancelled=False,
                period_start__lte=transaction_item.purchase_date,
                closing_date__gte=transaction_item.purchase_date,
            ).exists():
                locked_cards += 1
                continue
            before = card_transaction_snapshot(transaction_item)
            transaction_item.status = CardTransaction.Status.CANCELLED
            transaction_item.save(update_fields=["status", "updated_at"])
            CardTransactionAudit.objects.create(
                user=request.user,
                transaction=transaction_item,
                action=CardTransactionAudit.Action.CANCELLED,
                before=before,
                after=card_transaction_snapshot(transaction_item),
            )
            cancelled_cards += 1

        mapping["undone_at"] = timezone.now().isoformat()
        mapping["undone_movements"] = cancelled_movements
        mapping["undone_card_transactions"] = cancelled_cards
        batch.mapping = mapping
        batch.status = CsvImportBatch.Status.UNDONE
        batch.save(update_fields=["mapping", "status"])
    detail = f"{cancelled_movements} movimentação(ões) e {cancelled_cards} compra(s) de cartão canceladas com auditoria."
    if locked_cards:
        detail += f" {locked_cards} compra(s) em fatura fechada não puderam ser canceladas."
    messages.success(request, f"Importação desfeita: {detail}")
    return redirect("csv_import_list")


@login_required
def csv_import_report(request, batch_id):
    batch = get_object_or_404(CsvImportBatch, user=request.user, pk=batch_id)
    outcomes = (batch.mapping or {}).get("outcomes") or {}
    if not outcomes:
        messages.info(request, "O relatório fica disponível após a importação do lote.")
        return redirect("csv_import_map", batch_id=batch.pk)
    preview = _preview_csv_batch(batch)
    rows = []
    for row in preview:
        outcome = outcomes.get(str(row["index"]), {})
        if row["valid"]:
            rows.append({
                "date": row["date"],
                "description": row["description"],
                "amount": row["amount"],
                "movement_type": row["movement_type"],
                "category": outcome.get("category") or (row["category"].name if row.get("category") else "Sem categoria"),
                "outcome": outcome.get("outcome", ""),
                "reason": outcome.get("reason", ""),
            })
        else:
            rows.append({
                "date": None,
                "description": row.get("raw_preview", ""),
                "amount": None,
                "category": "",
                "outcome": outcome.get("outcome", "ignorada"),
                "reason": outcome.get("reason") or row["error"],
            })
    if request.GET.get("format") == "csv":
        from .templatetags.formatting import brl

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="relatorio-importacao-{batch.pk}.csv"'
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        writer.writerow(["Arquivo", batch.file_name])
        writer.writerow(["Situação", batch.get_status_display()])
        writer.writerow(["Importadas", batch.imported_count])
        writer.writerow(["Duplicadas detectadas", batch.duplicate_count])
        writer.writerow(["Ignoradas", batch.skipped_count])
        writer.writerow([])
        writer.writerow(["Data", "Descrição", "Valor", "Categoria", "Resultado", "Motivo"])
        for row in rows:
            writer.writerow([
                row["date"].strftime("%d/%m/%Y") if row["date"] else "",
                row["description"],
                brl(row["amount"]) if row["amount"] is not None else "",
                row["category"],
                row["outcome"],
                row["reason"],
            ])
        return response
    return render(request, "dashboard/csv_import_report.html", {"batch": batch, "rows": rows})


@login_required
def goal_list(request):
    goals = list(FinancialGoal.objects.filter(user=request.user).select_related("reserve_account").order_by("-is_active", "target_date", "name"))
    for goal in goals:
        contributions = goal.contributions.filter(user=request.user)
        confirmed = contributions.filter(status=GoalContribution.Status.CONFIRMED)
        planned = contributions.filter(status=GoalContribution.Status.PLANNED)
        goal.confirmed_total = goal.initial_saved
        goal.confirmed_total += sum(confirmed.filter(direction=GoalContribution.Direction.DEPOSIT).values_list("amount", flat=True), Decimal("0.00"))
        goal.confirmed_total -= sum(confirmed.filter(direction=GoalContribution.Direction.WITHDRAWAL).values_list("amount", flat=True), Decimal("0.00"))
        goal.planned_deposits = sum(planned.filter(direction=GoalContribution.Direction.DEPOSIT).values_list("amount", flat=True), Decimal("0.00"))
        goal.planned_withdrawals = sum(planned.filter(direction=GoalContribution.Direction.WITHDRAWAL).values_list("amount", flat=True), Decimal("0.00"))
        goal.remaining_amount = max(goal.target_amount - goal.confirmed_total, Decimal("0.00"))
        goal.progress_percent = min(int(goal.confirmed_total * 100 / goal.target_amount), 100)
        goal.contribution_rows = contributions.order_by("-date", "-created_at")
    has_accounts = FinancialAccount.objects.filter(user=request.user, is_active=True).exclude(
        account_type=FinancialAccount.AccountType.PREPAID
    ).count() >= 2
    return render(request, "dashboard/goals.html", {"goals": goals, "has_accounts": has_accounts})


@login_required
def goal_create(request):
    form = FinancialGoalForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        goal = form.save(commit=False)
        goal.user = request.user
        goal.save()
        messages.success(request, "Objetivo criado.")
        return redirect("goal_list")
    has_accounts = FinancialAccount.objects.filter(user=request.user, is_active=True).exclude(
        account_type=FinancialAccount.AccountType.PREPAID
    ).count() >= 2
    return render(request, "dashboard/goal_form.html", {"form": form, "editing": False, "has_accounts": has_accounts})


@login_required
def goal_edit(request, goal_id):
    goal = get_object_or_404(FinancialGoal, user=request.user, pk=goal_id)
    form = FinancialGoalForm(request.POST or None, user=request.user, instance=goal)
    if goal.contributions.exists():
        form.fields["reserve_account"].disabled = True
        form.fields["reserve_account"].help_text = "A conta de reserva fica fixa após registrar aportes, para preservar o histórico das transferências."
        form.fields["initial_saved"].disabled = True
        form.fields["initial_saved"].help_text = "O saldo inicial fica fixo após registrar aportes, para preservar a conciliação da caixinha."
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Objetivo atualizado.")
        return redirect("goal_list")
    return render(request, "dashboard/goal_form.html", {"form": form, "editing": True, "goal": goal, "has_accounts": True})


@login_required
@require_POST
def goal_toggle(request, goal_id):
    goal = get_object_or_404(FinancialGoal, user=request.user, pk=goal_id)
    goal.is_active = not goal.is_active
    goal.save(update_fields=["is_active", "updated_at"])
    messages.success(request, "Objetivo reativado." if goal.is_active else "Objetivo arquivado; contribuições e histórico foram preservados.")
    return redirect("goal_list")


@login_required
def goal_contribution_create(request, goal_id):
    goal = get_object_or_404(FinancialGoal, user=request.user, pk=goal_id, is_active=True)
    form = GoalContributionForm(request.POST or None, user=request.user, goal=goal, initial={"date": timezone.localdate(), "status": GoalContribution.Status.CONFIRMED})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            contribution = form.save(commit=False)
            contribution.user = request.user
            contribution.goal = goal
            contribution.save()
            _sync_goal_contribution_movement(contribution, request.user, created=True)
            GoalContributionAudit.objects.create(
                user=request.user,
                contribution=contribution,
                action=GoalContributionAudit.Action.CREATED,
                after=_goal_contribution_snapshot(contribution),
            )
        messages.success(request, "Aporte registrado; a transferência foi lançada nas contas de origem e destino.")
        return redirect("goal_list")
    return render(request, "dashboard/goal_contribution_form.html", {"form": form, "goal": goal, "editing": False})


@login_required
def goal_contribution_edit(request, contribution_id):
    contribution = get_object_or_404(GoalContribution.objects.select_related("goal", "movement"), user=request.user, pk=contribution_id)
    if contribution.status == GoalContribution.Status.CANCELLED:
        messages.error(request, "Aportes cancelados ficam somente para consulta.")
        return redirect("goal_list")
    form = GoalContributionForm(request.POST or None, user=request.user, goal=contribution.goal, instance=contribution)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            before = _goal_contribution_snapshot(contribution)
            contribution = form.save(commit=False)
            contribution.user = request.user
            contribution.goal = form.instance.goal
            contribution.save()
            _sync_goal_contribution_movement(contribution, request.user)
            contribution.refresh_from_db()
            GoalContributionAudit.objects.create(
                user=request.user,
                contribution=contribution,
                action=GoalContributionAudit.Action.UPDATED,
                before=before,
                after=_goal_contribution_snapshot(contribution),
            )
        messages.success(request, "Aporte atualizado; a transferência e a projeção foram sincronizadas.")
        return redirect("goal_list")
    return render(request, "dashboard/goal_contribution_form.html", {"form": form, "goal": contribution.goal, "contribution": contribution, "editing": True})


@login_required
@require_POST
def goal_contribution_cancel(request, contribution_id):
    with transaction.atomic():
        contribution = get_object_or_404(GoalContribution.objects.select_for_update().select_related("goal", "movement"), user=request.user, pk=contribution_id)
        if contribution.status != GoalContribution.Status.CANCELLED:
            before = _goal_contribution_snapshot(contribution)
            contribution.status = GoalContribution.Status.CANCELLED
            contribution.save(update_fields=["status", "updated_at"])
            _sync_goal_contribution_movement(contribution, request.user)
            GoalContributionAudit.objects.create(
                user=request.user,
                contribution=contribution,
                action=GoalContributionAudit.Action.CANCELLED,
                before=before,
                after=_goal_contribution_snapshot(contribution),
            )
    messages.success(request, "Aporte cancelado e transferência anulada; o histórico foi preservado.")
    return redirect("goal_list")


@login_required
def goal_contribution_history(request, contribution_id):
    contribution = get_object_or_404(GoalContribution.objects.select_related("goal"), user=request.user, pk=contribution_id)
    return render(request, "dashboard/goal_contribution_history.html", {
        "contribution": contribution,
        "entries": contribution.audit_entries.filter(user=request.user),
    })


@login_required
def card_transaction_list(request):
    from django.core.paginator import Paginator

    today = timezone.localdate()
    year, month = _selected_period(request, today)
    start = date(year, month, 1)
    end = date(year + (month == 12), 1 if month == 12 else month + 1, 1)
    transactions = CardTransaction.objects.filter(
        user=request.user, purchase_date__gte=start, purchase_date__lt=end
    ).select_related("card", "category", "purchase_plan").order_by("-purchase_date", "-created_at")
    totals_qs = transactions.exclude(status=CardTransaction.Status.CANCELLED)
    totals = totals_qs.aggregate(
        total=Sum("amount"),
        confirmed=Sum("amount", filter=Q(status=CardTransaction.Status.CONFIRMED)),
        planned=Sum("amount", filter=Q(status=CardTransaction.Status.PLANNED)),
        count=Count("id"),
    )
    paginator = Paginator(transactions, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)
    per_card_totals = {
        row["card_id"]: row
        for row in totals_qs.order_by().values("card_id").annotate(
            total=Sum("amount"),
            confirmed=Sum("amount", filter=Q(status=CardTransaction.Status.CONFIRMED)),
            planned=Sum("amount", filter=Q(status=CardTransaction.Status.PLANNED)),
            count=Count("id"),
        )
    }
    groups_by_card = {}
    for item in page_obj.object_list:
        group = groups_by_card.setdefault(item.card_id, {"card": item.card, "transactions": []})
        group["transactions"].append(item)
    card_groups = []
    for card_id in sorted(groups_by_card, key=lambda cid: groups_by_card[cid]["card"].name.casefold()):
        group = groups_by_card[card_id]
        card_totals = per_card_totals.get(card_id, {})
        group["total_amount"] = card_totals.get("total") or Decimal("0.00")
        group["confirmed_amount"] = card_totals.get("confirmed") or Decimal("0.00")
        group["planned_amount"] = card_totals.get("planned") or Decimal("0.00")
        group["total_count"] = card_totals.get("count") or 0
        card_groups.append(group)
    month_labels = [
        "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
        "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
    ]
    return render(request, "dashboard/card_transactions.html", {
        "transactions": page_obj.object_list,
        "page_obj": page_obj,
        "period_year": year,
        "period_month": month,
        "period_label": f"{month:02d}/{year}",
        "months": list(enumerate(month_labels, start=1)),
        "years": range(2025, max(today.year + 3, year + 1)),
        "total_amount": totals["total"] or Decimal("0.00"),
        "confirmed_amount": totals["confirmed"] or Decimal("0.00"),
        "planned_amount": totals["planned"] or Decimal("0.00"),
        "total_count": totals["count"] or 0,
        "card_groups": card_groups,
    })


@login_required
def card_transaction_create(request):
    today = timezone.localdate()
    form = CardPurchaseForm(request.POST or None, user=request.user, initial={
        "purchase_date": today,
        "status": CardPurchase.Status.CONFIRMED,
    })
    if request.method == "POST" and form.is_valid():
        purchase = form.save(commit=False)
        purchase.user = request.user
        purchase.status = form.cleaned_data["status"]
        with transaction.atomic():
            purchase.save()
            installments = _create_purchase_installments(purchase, request.user)
            CardPurchaseAudit.objects.create(
                user=request.user,
                purchase=purchase,
                action=CardPurchaseAudit.Action.CREATED,
                after=card_purchase_snapshot(purchase),
            )
        if purchase.installment_count > 1:
            state = "realizadas" if purchase.status == CardPurchase.Status.CONFIRMED else "previstas"
            messages.success(request, f"Compra registrada em {purchase.installment_count} parcelas, somando R$ {purchase.total_amount:.2f}; todas foram marcadas como {state}.")
        else:
            messages.success(request, "Compra realizada registrada." if purchase.status == CardPurchase.Status.CONFIRMED else "Previsão de compra registrada.")
        query = urlencode({"mes": purchase.purchase_date.month, "ano": purchase.purchase_date.year})
        return redirect(f"{reverse('card_transaction_list')}?{query}")
    has_cards = PaymentCard.objects.filter(user=request.user, is_active=True, card_type=PaymentCard.CardType.CREDIT).exists()
    has_categories = Category.objects.filter(user=request.user, is_active=True, kind=Category.Kind.EXPENSE).exists()
    return render(request, "dashboard/card_transaction_form.html", {
        "form": form, "editing": False, "has_cards": has_cards, "has_categories": has_categories,
    })


@login_required
def card_transaction_edit(request, transaction_id):
    transaction_item = get_object_or_404(
        CardTransaction.objects.select_related("purchase_plan").filter(user=request.user).exclude(status=CardTransaction.Status.CANCELLED),
        pk=transaction_id,
    )
    if transaction_item.purchase_plan_id:
        purchase = transaction_item.purchase_plan
        before = card_purchase_snapshot(purchase)
        form = CardPurchaseForm(request.POST or None, user=request.user, instance=purchase)
        if request.method == "POST" and form.is_valid():
            if _purchase_plan_is_locked(purchase):
                form.add_error(None, "Esta compra tem parcelas em fatura fechada. Anule a fatura antes de alterar o parcelamento.")
            else:
                with transaction.atomic():
                    previous_installments = list(purchase.installments.select_for_update().exclude(status=CardTransaction.Status.CANCELLED))
                    for old_item in previous_installments:
                        old_snapshot = card_transaction_snapshot(old_item)
                        old_item.status = CardTransaction.Status.CANCELLED
                        old_item.save(update_fields=["status", "updated_at"])
                        CardTransactionAudit.objects.create(
                            user=request.user,
                            transaction=old_item,
                            action=CardTransactionAudit.Action.CANCELLED,
                            before=old_snapshot,
                            after=card_transaction_snapshot(old_item),
                        )
                    purchase = form.save(commit=False)
                    purchase.user = request.user
                    purchase.status = form.cleaned_data["status"]
                    purchase.save()
                    _create_purchase_installments(purchase, request.user)
                    CardPurchaseAudit.objects.create(
                        user=request.user,
                        purchase=purchase,
                        action=CardPurchaseAudit.Action.UPDATED,
                        before=before,
                        after=card_purchase_snapshot(purchase),
                    )
                messages.success(request, "Compra e todas as parcelas foram atualizadas; as parcelas anteriores continuam no histórico.")
                query = urlencode({"mes": purchase.purchase_date.month, "ano": purchase.purchase_date.year})
                return redirect(f"{reverse('card_transaction_list')}?{query}")
        has_cards = PaymentCard.objects.filter(user=request.user, is_active=True, card_type=PaymentCard.CardType.CREDIT).exists()
        has_categories = Category.objects.filter(user=request.user, is_active=True, kind=Category.Kind.EXPENSE).exists()
        return render(request, "dashboard/card_transaction_form.html", {
            "form": form, "editing": True, "transaction": transaction_item, "purchase": purchase,
            "has_cards": has_cards, "has_categories": has_categories,
        })

    before = card_transaction_snapshot(transaction_item)
    form = CardTransactionForm(request.POST or None, user=request.user, instance=transaction_item)
    if request.method == "POST" and form.is_valid():
        transaction_item = form.save(commit=False)
        transaction_item.status = form.cleaned_data["status"]
        with transaction.atomic():
            transaction_item.save()
            CardTransactionAudit.objects.create(
                user=request.user,
                transaction=transaction_item,
                action=CardTransactionAudit.Action.UPDATED,
                before=before,
                after=card_transaction_snapshot(transaction_item),
            )
        messages.success(request, "Compra atualizada; previsão e realizado foram ajustados conforme a situação escolhida.")
        query = urlencode({"mes": transaction_item.purchase_date.month, "ano": transaction_item.purchase_date.year})
        return redirect(f"{reverse('card_transaction_list')}?{query}")
    has_cards = PaymentCard.objects.filter(user=request.user, is_active=True, card_type=PaymentCard.CardType.CREDIT).exists()
    has_categories = Category.objects.filter(user=request.user, is_active=True, kind=Category.Kind.EXPENSE).exists()
    return render(request, "dashboard/card_transaction_form.html", {
        "form": form, "editing": True, "transaction": transaction_item,
        "has_cards": has_cards, "has_categories": has_categories,
    })


@login_required
@require_POST
def card_transaction_cancel(request, transaction_id):
    with transaction.atomic():
        transaction_item = get_object_or_404(
            CardTransaction.objects.select_for_update().select_related("purchase_plan").filter(user=request.user).exclude(status=CardTransaction.Status.CANCELLED),
            pk=transaction_id,
        )
        if transaction_item.purchase_plan_id:
            purchase = CardPurchase.objects.select_for_update().get(pk=transaction_item.purchase_plan_id, user=request.user)
            if _purchase_plan_is_locked(purchase):
                messages.error(request, "Esta compra tem parcelas em fatura fechada. Anule a fatura antes de cancelar o parcelamento.")
                query = urlencode({"mes": transaction_item.purchase_date.month, "ano": transaction_item.purchase_date.year})
                return redirect(f"{reverse('card_transaction_list')}?{query}")
            before = card_purchase_snapshot(purchase)
            rows = list(purchase.installments.select_for_update().exclude(status=CardTransaction.Status.CANCELLED))
            purchase.status = CardPurchase.Status.CANCELLED
            purchase.save(update_fields=["status", "updated_at"])
            for row in rows:
                row_before = card_transaction_snapshot(row)
                row.status = CardTransaction.Status.CANCELLED
                row.save(update_fields=["status", "updated_at"])
                CardTransactionAudit.objects.create(
                    user=request.user,
                    transaction=row,
                    action=CardTransactionAudit.Action.CANCELLED,
                    before=row_before,
                    after=card_transaction_snapshot(row),
                )
            CardPurchaseAudit.objects.create(
                user=request.user,
                purchase=purchase,
                action=CardPurchaseAudit.Action.CANCELLED,
                before=before,
                after=card_purchase_snapshot(purchase),
            )
            messages.success(request, "Compra e todas as parcelas foram canceladas; os registros foram preservados no histórico.")
            query = urlencode({"mes": purchase.purchase_date.month, "ano": purchase.purchase_date.year})
            return redirect(f"{reverse('card_transaction_list')}?{query}")

        if CardInvoice.objects.filter(
            user=request.user,
            card=transaction_item.card,
            is_cancelled=False,
            period_start__lte=transaction_item.purchase_date,
            closing_date__gte=transaction_item.purchase_date,
        ).exists():
            messages.error(request, "Esta compra pertence a uma fatura fechada e não pode ser cancelada.")
            query = urlencode({"mes": transaction_item.purchase_date.month, "ano": transaction_item.purchase_date.year})
            return redirect(f"{reverse('card_transaction_list')}?{query}")
        before = card_transaction_snapshot(transaction_item)
        transaction_item.status = CardTransaction.Status.CANCELLED
        transaction_item.save(update_fields=["status", "updated_at"])
        CardTransactionAudit.objects.create(
            user=request.user,
            transaction=transaction_item,
            action=CardTransactionAudit.Action.CANCELLED,
            before=before,
            after=card_transaction_snapshot(transaction_item),
        )
    messages.success(request, "Compra cancelada; o registro foi mantido para consulta.")
    query = urlencode({"mes": transaction_item.purchase_date.month, "ano": transaction_item.purchase_date.year})
    return redirect(f"{reverse('card_transaction_list')}?{query}")


@login_required
def card_transaction_history(request, transaction_id):
    transaction_item = get_object_or_404(CardTransaction.objects.select_related("purchase_plan"), user=request.user, pk=transaction_id)
    entries = transaction_item.audit_entries.filter(user=request.user)
    purchase_entries = transaction_item.purchase_plan.audit_entries.filter(user=request.user) if transaction_item.purchase_plan_id else []
    return render(request, "dashboard/card_transaction_history.html", {
        "transaction": transaction_item,
        "entries": entries,
        "purchase_entries": purchase_entries,
    })


@login_required
def card_invoice_list(request):
    today = timezone.localdate()
    year, month = _selected_period(request, today)
    month_labels = [
        "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
        "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
    ]
    statements = card_statement_snapshot(request.user, year, month, today)
    active_statements = [row for row in statements if not row.get("is_voided")]
    card_totals_by_id = {}
    for row in active_statements:
        group = card_totals_by_id.setdefault(row["card"].pk, {
            "card": row["card"],
            "realized": Decimal("0.00"), "forecast": Decimal("0.00"),
            "projected_total": Decimal("0.00"), "paid_amount": Decimal("0.00"),
            "balance_due": Decimal("0.00"),
        })
        group["realized"] += row["realized"]
        group["forecast"] += row["forecast"]
        group["projected_total"] += row["projected_total"]
        group["paid_amount"] += row["paid_amount"]
        group["balance_due"] += row["balance_due"]
    card_groups = sorted(card_totals_by_id.values(), key=lambda g: g["card"].name.casefold())
    return render(request, "dashboard/card_invoices.html", {
        "statements": statements,
        "realized_total": sum((row["realized"] for row in active_statements), Decimal("0.00")),
        "forecast_total": sum((row["forecast"] for row in active_statements), Decimal("0.00")),
        "projected_total": sum((row["projected_total"] for row in active_statements), Decimal("0.00")),
        "paid_total": sum((row["paid_amount"] for row in active_statements), Decimal("0.00")),
        "balance_due_total": sum((row["balance_due"] for row in active_statements), Decimal("0.00")),
        "card_groups": card_groups,
        "period_year": year,
        "period_month": month,
        "period_label": f"{month_labels[month - 1]} de {year}",
        "months": list(enumerate(month_labels, start=1)),
        "years": range(2025, max(today.year + 2, year + 1)),
    })


@login_required
@require_POST
def card_invoice_close(request, card_id):
    try:
        requested_close = date.fromisoformat(request.POST.get("closing_date", ""))
    except ValueError:
        messages.error(request, "Data de fechamento inválida.")
        return redirect("card_invoice_list")

    today = timezone.localdate()
    if requested_close >= today:
        messages.error(request, "Só é possível fechar a fatura depois que o dia de fechamento tiver passado.")
        return redirect(f"{reverse('card_invoice_list')}?mes={requested_close.month}&ano={requested_close.year}")

    with transaction.atomic():
        card = get_object_or_404(
            PaymentCard.objects.select_for_update(),
            user=request.user,
            pk=card_id,
            card_type=PaymentCard.CardType.CREDIT,
        )
        existing = CardInvoice.objects.filter(user=request.user, card=card, closing_date=requested_close, is_cancelled=False).first()
        if existing:
            messages.info(request, "Esta fatura já foi fechada.")
            due_date = existing.due_date
        else:
            period_start, closing_date, due_date = invoice_dates(requested_close, card.closing_day, card.due_day)
            if closing_date != requested_close:
                messages.error(request, "A data informada não corresponde ao dia de fechamento deste cartão.")
                return redirect("card_invoice_list")

            items = list(CardTransaction.objects.select_for_update().filter(
                user=request.user,
                card=card,
                purchase_date__gte=period_start,
                purchase_date__lte=closing_date,
            ).exclude(status=CardTransaction.Status.CANCELLED))
            pending = [item for item in items if item.status == CardTransaction.Status.PLANNED]
            if pending:
                messages.error(request, "Há previsões neste ciclo. Marque as compras que ocorreram como realizadas ou cancele as que não ocorreram antes de fechar.")
                due_date = None
            else:
                realized = [item for item in items if item.status == CardTransaction.Status.CONFIRMED]
                total = sum((item.amount for item in realized), Decimal("0.00"))
                if not realized or total <= 0:
                    messages.error(request, "Não há compras realizadas para fechar neste ciclo.")
                    due_date = None
                else:
                    invoice = CardInvoice.objects.create(
                        user=request.user,
                        card=card,
                        period_start=period_start,
                        closing_date=closing_date,
                        due_date=due_date,
                        amount=total,
                        revision=(CardInvoice.objects.filter(user=request.user, card=card, closing_date=closing_date).aggregate(max_revision=Max("revision"))["max_revision"] or 0) + 1,
                    )
                    CardInvoiceLine.objects.bulk_create([
                        CardInvoiceLine(
                            invoice=invoice,
                            transaction=item,
                            amount=item.amount,
                            description_snapshot=(
                                f"{item.description} · parcela {item.installment_number}/{item.installment_count}"
                                if item.purchase_plan_id else item.description
                            ),
                            category_snapshot=item.category.name,
                            purchase_date_snapshot=item.purchase_date,
                            status_snapshot=item.status,
                        )
                        for item in realized
                    ])
                    CardInvoiceAudit.objects.create(
                        user=request.user,
                        invoice=invoice,
                        action=CardInvoiceAudit.Action.CLOSED,
                        after=card_invoice_snapshot(invoice),
                    )
                    messages.success(request, "Fatura fechada; o valor ficou congelado para pagamento.")

    if due_date:
        return redirect(f"{reverse('card_invoice_list')}?mes={due_date.month}&ano={due_date.year}")
    return redirect("card_invoice_list")


@login_required
@require_POST
def card_invoice_cancel(request, invoice_id):
    with transaction.atomic():
        invoice = get_object_or_404(
            CardInvoice.objects.select_for_update().select_related("card"),
            user=request.user,
            pk=invoice_id,
            is_cancelled=False,
        )
        has_active_payment = CardInvoicePayment.objects.filter(invoice=invoice, is_cancelled=False).exists()
        if has_active_payment:
            messages.error(request, "Cancele primeiro o pagamento antes de anular a fatura.")
            return redirect(f"{reverse('card_invoice_list')}?mes={invoice.due_date.month}&ano={invoice.due_date.year}")
        before = card_invoice_snapshot(invoice)
        invoice.is_cancelled = True
        invoice.voided_at = timezone.now()
        invoice.save(update_fields=["is_cancelled", "voided_at", "updated_at"])
        CardInvoiceAudit.objects.create(
            user=request.user,
            invoice=invoice,
            action=CardInvoiceAudit.Action.VOIDED,
            before=before,
            after=card_invoice_snapshot(invoice),
        )
    messages.success(request, "Fatura anulada e preservada no histórico. Os lançamentos podem ser corrigidos e fechados novamente.")
    return redirect(f"{reverse('card_invoice_list')}?mes={invoice.due_date.month}&ano={invoice.due_date.year}")


@login_required
def card_invoice_payment(request, invoice_id):
    invoice = get_object_or_404(
        CardInvoice.objects.select_related("card", "card__paying_account"),
        user=request.user,
        pk=invoice_id,
        is_cancelled=False,
    )
    payment = CardInvoicePayment.objects.filter(invoice=invoice).first()
    action = (
        CardInvoicePaymentAudit.Action.UPDATED
        if payment is not None
        else CardInvoicePaymentAudit.Action.CREATED
    )
    before = card_invoice_payment_snapshot(payment) if payment is not None else None
    form = CardInvoicePaymentForm(request.POST or None, user=request.user, invoice=invoice, instance=payment)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            payment_item = form.save(commit=False)
            payment_item.user = request.user
            payment_item.invoice = invoice
            payment_item.amount = invoice.amount
            payment_item.is_cancelled = False
            payment_item.save()
            after = card_invoice_payment_snapshot(payment_item)
            if before != after:
                CardInvoicePaymentAudit.objects.create(
                    user=request.user,
                    payment=payment_item,
                    action=action,
                    before=before,
                    after=after,
                )
        messages.success(request, "Pagamento integral da fatura registrado; ele altera o saldo da conta, sem lançar a compra novamente como despesa.")
        return redirect(f"{reverse('card_invoice_list')}?mes={invoice.due_date.month}&ano={invoice.due_date.year}")
    return render(request, "dashboard/card_invoice_payment_form.html", {
        "form": form,
        "invoice": invoice,
        "payment": payment,
    })


@login_required
@require_POST
def card_invoice_payment_cancel(request, invoice_id):
    with transaction.atomic():
        payment = get_object_or_404(
            CardInvoicePayment.objects.select_for_update().select_related("invoice", "invoice__card", "account"),
            user=request.user,
            invoice_id=invoice_id,
            is_cancelled=False,
        )
        before = card_invoice_payment_snapshot(payment)
        payment.is_cancelled = True
        payment.save(update_fields=["is_cancelled", "updated_at"])
        CardInvoicePaymentAudit.objects.create(
            user=request.user,
            payment=payment,
            action=CardInvoicePaymentAudit.Action.CANCELLED,
            before=before,
            after=card_invoice_payment_snapshot(payment),
        )
    messages.success(request, "Pagamento cancelado; o débito foi removido do saldo e a fatura voltou a ficar em aberto.")
    return redirect(f"{reverse('card_invoice_list')}?mes={payment.invoice.due_date.month}&ano={payment.invoice.due_date.year}")


@login_required
def card_invoice_history(request, invoice_id):
    invoice = get_object_or_404(
        CardInvoice.objects.select_related("card", "payment", "payment__account"),
        user=request.user,
        pk=invoice_id,
    )
    payment = getattr(invoice, "payment", None)
    payment_entries = payment.audit_entries.filter(user=request.user) if payment else []
    return render(request, "dashboard/card_invoice_history.html", {
        "invoice": invoice,
        "entries": invoice.audit_entries.filter(user=request.user),
        "payment": payment,
        "payment_entries": payment_entries,
    })


@login_required
def movement_list(request):
    from django.core.paginator import Paginator

    # Padrão: mês corrente (visível na URL e editável nos filtros).
    # ?todos=1 mostra tudo; qualquer filtro explícito também substitui o padrão.
    filter_keys = ("q", "tipo", "conta", "categoria", "situacao", "origem", "de", "ate")
    if not request.GET.get("todos") and not any(key in request.GET for key in filter_keys):
        from calendar import monthrange

        today = timezone.localdate()
        params = request.GET.copy()
        params["de"] = today.replace(day=1).isoformat()
        params["ate"] = today.replace(day=monthrange(today.year, today.month)[1]).isoformat()
        return redirect(f"{reverse('movement_list')}?{params.urlencode()}")

    filter_form, movements, totals, filters_applied = filter_movements(request.user, request.GET)
    paginator = Paginator(movements, 50)
    page_number = request.GET.get("page")
    page_obj = paginator.get_page(page_number)

    params = request.GET.copy()
    params.pop("page", None)
    params.pop("todos", None)
    querystring = params.urlencode()
    has_active_filters = any(
        value for key, value in request.GET.items() if key not in ("page", "todos") and value
    )

    cleaned_filters = filter_form.cleaned_data if (filter_form.is_bound and filter_form.is_valid()) else {}
    anchor_start = cleaned_filters.get("de")
    if anchor_start is None:
        anchor_start = FinancialMovement.objects.filter(user=request.user).aggregate(
            first_date=Min("competence_date")
        )["first_date"]
    previous_as_of = None
    previous_balance = Decimal("0.00")
    if anchor_start is not None:
        previous_as_of = anchor_start - timedelta(days=1)
        previous_balance = consolidated_balance_before(
            request.user, anchor_start, account=cleaned_filters.get("conta")
        )

    return render(request, "dashboard/movements.html", {
        "movements": page_obj.object_list,
        "page_obj": page_obj,
        "filter_form": filter_form,
        "filters_applied": filters_applied,
        "has_active_filters": has_active_filters,
        "querystring": querystring,
        "result_count": totals["count"],
        "result_entries": totals["entries"],
        "result_expenses": totals["expenses"],
        "result_transfers": totals["transfers"],
        "previous_balance": previous_balance,
        "previous_as_of": previous_as_of,
    })


@login_required
def movement_create(request):
    initial = {}
    if request.method == "GET":
        # Atalho do Orçamento ("Lançar realizado"): categoria, valor sugerido e mês.
        categoria_pk = request.GET.get("categoria", "")
        categoria = None
        if categoria_pk:
            try:
                categoria = Category.objects.filter(user=request.user, pk=categoria_pk).first()
            except (ValidationError, ValueError):
                categoria = None
        if categoria is not None:
            initial["category"] = categoria.pk
            initial["movement_type"] = (
                FinancialMovement.MovementType.INCOME
                if categoria.kind == Category.Kind.INCOME
                else FinancialMovement.MovementType.EXPENSE
            )
        try:
            valor = Decimal(request.GET.get("valor", ""))
            if valor > 0:
                initial["amount"] = valor
        except Exception:
            pass
        try:
            mes = int(request.GET.get("mes", ""))
            ano = int(request.GET.get("ano", ""))
            if 1 <= mes <= 12:
                initial["competence_date"] = date(ano, mes, 1)
        except Exception:
            pass
    form = FinancialMovementForm(request.POST or None, user=request.user, initial=initial)
    form.instance.user = request.user
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            movement = form.save()
            FinancialMovementAudit.objects.create(
                user=request.user,
                movement=movement,
                action=FinancialMovementAudit.Action.CREATED,
                after=movement_snapshot(movement),
            )
        messages.success(request, "Movimentação registrada.")
        return redirect("movement_list")
    return render(request, "dashboard/movement_form.html", {"form": form})


@login_required
def conversation_entry(request):
    if request.method == "POST" and request.POST.get("step") == "confirm":
        original_text = " ".join(request.POST.get("original_text", "").split())
        entry_kind = request.POST.get("entry_kind", "movement")
        if entry_kind == "card_purchase":
            form = CardPurchaseForm(request.POST, user=request.user)
            form.instance.user = request.user
        else:
            form = FinancialMovementForm(request.POST, user=request.user)
            form.instance.user = request.user
            form.instance.source = FinancialMovement.Source.CONVERSATION
            form.instance.original_description = original_text[:240]
            form.instance.normalized_description = _normalize_import_description(original_text)[:240]
        if not original_text:
            form.add_error(None, "A frase original não foi preservada. Recomece o lançamento por texto.")
        if entry_kind != "card_purchase" and form.is_valid():
            movement_type = form.cleaned_data.get("movement_type")
            if (entry_kind == "transfer") != (movement_type == FinancialMovement.MovementType.TRANSFER):
                form.add_error(None, "O tipo desta movimentação não corresponde à transferência interpretada. Recomece o lançamento.")
            if movement_type in {FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.EXPENSE} and not form.cleaned_data.get("account"):
                form.add_error("account", "Selecione a conta usada para que o saldo seja atualizado corretamente.")
            if movement_type in {FinancialMovement.MovementType.INCOME, FinancialMovement.MovementType.EXPENSE} and not form.cleaned_data.get("category"):
                form.add_error("category", "Selecione a categoria para classificar este lançamento.")
        if form.is_valid() and not form.errors:
            if entry_kind == "card_purchase":
                purchase = form.save(commit=False)
                purchase.user = request.user
                with transaction.atomic():
                    purchase.save()
                    _create_purchase_installments(purchase, request.user)
                    CardPurchaseAudit.objects.create(
                        user=request.user, purchase=purchase,
                        action=CardPurchaseAudit.Action.CREATED,
                        after=card_purchase_snapshot(purchase),
                    )
                    _learn_conversation_category(
                        request.user, Category.Kind.EXPENSE, purchase.category, purchase.description
                    )
                request.session["conversation_last_action"] = {
                    "kind": "card_purchase",
                    "purchase_id": str(purchase.pk),
                    "description": purchase.description,
                }
                messages.success(request, "Compra no cartão registrada; parcelas e previsões foram criadas sem lançar uma despesa bancária duplicada.")
                return redirect("card_transaction_list")
            with transaction.atomic():
                movement = form.save()
                FinancialMovementAudit.objects.create(
                    user=request.user,
                    movement=movement,
                    action=FinancialMovementAudit.Action.CREATED,
                    after=movement_snapshot(movement),
                )
                _learn_conversation_category(
                    request.user, movement.movement_type, movement.category, movement.description
                )
            request.session["conversation_last_action"] = {
                "kind": "movement",
                "movement_id": str(movement.pk),
                "description": movement.description,
            }
            messages.success(request, "Transferência própria registrada." if movement.movement_type == FinancialMovement.MovementType.TRANSFER else "Lançamento por texto confirmado e registrado no histórico.")
            return redirect("movement_list")
        return render(request, "dashboard/conversation_entry.html", {
            "preview": True,
            "original_text": original_text,
            "form": form,
            "entry_kind": entry_kind,
        })

    text_form = ConversationEntryTextForm(request.POST or None)
    if request.method == "POST" and text_form.is_valid():
        original_text = text_form.cleaned_data["text"]
        try:
            force_kind = request.POST.get("convert_kind") or None
            if force_kind not in ("movement", "card_purchase"):
                force_kind = None
            parsed = _parse_conversation_entry(original_text, request.user, force_kind=force_kind)
        except ValueError as exc:
            text_form.add_error("text", str(exc))
        else:
            entry_kind = parsed["kind"]
            matched_category = parsed["category"]
            matched_account = parsed["account"]
            hints = []
            if entry_kind == "movement" and matched_account is None:
                hints.append("Selecione a conta usada; sem ela o saldo não será atualizado.")
            if entry_kind == "movement" and matched_category is None:
                hints.append("Selecione uma categoria para classificar o lançamento.")
            if entry_kind == "transfer":
                if matched_account is None:
                    hints.append("Selecione a conta de origem da transferência.")
                if parsed["destination_account"] is None:
                    hints.append("Selecione a conta de destino da transferência.")
            if entry_kind == "card_purchase":
                if parsed["card"] is None:
                    hints.append("Selecione o cartão de crédito usado na compra.")
                if matched_category is None:
                    hints.append("Selecione uma categoria de despesa para a compra.")
            if parsed["date_was_inferred"]:
                hints.append("A frase não indicou data; preenchi hoje. Confira ou ajuste antes de salvar.")
            for name in parsed.get("unrecognized", []):
                hints.append(f"Não reconheci {name}. Confira ou selecione manualmente.")
            confidence_rows = [
                {"label": label, "level": level}
                for label, level in parsed.get("confidence", {}).items()
            ]
            low_fields = [item["label"] for item in confidence_rows if item["level"] == "Baixa"]
            if low_fields:
                hints.append("Confiança baixa em: " + ", ".join(low_fields) + ". Confira antes de salvar.")
            parsed_suggestions = parsed.get("suggestions") or {}

            def _suggestion_rows(objs):
                return [{"pk": str(obj.pk), "label": obj.name} for obj in (objs or [])]

            suggestions = {
                "accounts": _suggestion_rows(parsed_suggestions.get("accounts")),
                "cards": _suggestion_rows(parsed_suggestions.get("cards")),
                "categories": _suggestion_rows(parsed_suggestions.get("categories")),
                "destination_accounts": _suggestion_rows(parsed_suggestions.get("destination_accounts")),
            }
            convert_kind = None
            if entry_kind == "movement" and parsed["initial"].get("movement_type") == FinancialMovement.MovementType.EXPENSE:
                convert_kind = "card_purchase"
            elif entry_kind == "card_purchase":
                convert_kind = "movement"
            form = CardPurchaseForm(user=request.user, initial=parsed["initial"]) if entry_kind == "card_purchase" else FinancialMovementForm(user=request.user, initial=parsed["initial"])
            return render(request, "dashboard/conversation_entry.html", {
                "preview": True,
                "original_text": original_text,
                "form": form,
                "hints": hints,
                "confidence": confidence_rows,
                "entry_kind": entry_kind,
                "suggestions": suggestions,
                "convert_kind": convert_kind,
            })
    return render(request, "dashboard/conversation_entry.html", {
        "text_form": text_form,
        "examples": [
            "Gastei R$ 200 no cartão Nubank em 3x ontem",
            "Paguei o aluguel de R$ 1.800 dia 10 na conta Santander",
            "Caiu meu salário de R$ 5.200 hoje na Santander",
            "Comprei por oitenta e quatro reais e noventa centavos no mercado",
        ],
    })


@login_required
@require_POST
def conversation_undo(request):
    data = request.session.pop("conversation_last_action", None)
    if not data:
        # Nova sessão (ex.: após logout/login): desfaz a última movimentação
        # criada por texto que ainda esteja vigente, direto do banco.
        latest = (
            FinancialMovement.objects.filter(user=request.user, source=FinancialMovement.Source.CONVERSATION)
            .exclude(status=FinancialMovement.Status.CANCELLED)
            .order_by("-created_at")
            .first()
        )
        if latest is not None:
            data = {"kind": "movement", "movement_id": str(latest.pk)}
    if not data:
        messages.info(request, "Não há lançamento por texto recente para desfazer.")
        return redirect("dashboard")
    if data.get("kind") == "card_purchase":
        purchase = CardPurchase.objects.filter(user=request.user, pk=data.get("purchase_id", "")).first()
        if purchase is None:
            messages.info(request, "O lançamento já não existe para ser desfeito.")
            return redirect("dashboard")
        if _purchase_plan_is_locked(purchase):
            request.session["conversation_last_action"] = data
            messages.error(request, "Esta compra tem parcelas em fatura fechada e não pode ser desfeita por aqui.")
            return redirect("dashboard")
        with transaction.atomic():
            before = card_purchase_snapshot(purchase)
            rows = list(purchase.installments.select_for_update().exclude(status=CardTransaction.Status.CANCELLED))
            purchase.status = CardPurchase.Status.CANCELLED
            purchase.save(update_fields=["status", "updated_at"])
            for row in rows:
                row_before = card_transaction_snapshot(row)
                row.status = CardTransaction.Status.CANCELLED
                row.save(update_fields=["status", "updated_at"])
                CardTransactionAudit.objects.create(
                    user=request.user,
                    transaction=row,
                    action=CardTransactionAudit.Action.CANCELLED,
                    before=row_before,
                    after=card_transaction_snapshot(row),
                )
            CardPurchaseAudit.objects.create(
                user=request.user,
                purchase=purchase,
                action=CardPurchaseAudit.Action.CANCELLED,
                before=before,
                after=card_purchase_snapshot(purchase),
            )
        messages.success(request, "Último lançamento por texto desfeito: compra cancelada com auditoria.")
        query = urlencode({"mes": purchase.purchase_date.month, "ano": purchase.purchase_date.year})
        return redirect(f"{reverse('card_transaction_list')}?{query}")

    movement = FinancialMovement.objects.filter(
        user=request.user, pk=data.get("movement_id", "")
    ).exclude(status=FinancialMovement.Status.CANCELLED).first()
    if movement is None:
        messages.info(request, "O lançamento já não existe ou já foi cancelado.")
        return redirect("dashboard")
    with transaction.atomic():
        before = movement_snapshot(movement)
        movement.status = FinancialMovement.Status.CANCELLED
        movement.save(update_fields=["status", "updated_at"])
        FinancialMovementAudit.objects.create(
            user=request.user,
            movement=movement,
            action=FinancialMovementAudit.Action.UPDATED,
            before=before,
            after=movement_snapshot(movement),
        )
    messages.success(request, "Último lançamento por texto desfeito: movimentação cancelada com auditoria.")
    return redirect("movement_list")


@login_required
def movement_edit(request, movement_id):
    movement = get_object_or_404(
        FinancialMovement.objects.filter(user=request.user).exclude(status=FinancialMovement.Status.CANCELLED),
        pk=movement_id,
    )
    try:
        movement.goal_contribution
    except GoalContribution.DoesNotExist:
        pass
    else:
        messages.error(request, "Esta transferência pertence a um aporte de objetivo. Edite ou cancele o aporte na página Objetivos.")
        return redirect("goal_list")
    try:
        movement.debt_payment
    except DebtPayment.DoesNotExist:
        pass
    else:
        messages.error(request, "Esta despesa pertence a um pagamento de dívida. Edite ou cancele o pagamento na página Dívidas.")
        return redirect("debt_list")
    before = movement_snapshot(movement)
    form = FinancialMovementForm(request.POST or None, user=request.user, instance=movement)
    form.instance.user = request.user
    if request.method == "POST" and form.is_valid():
        if not form.has_changed():
            messages.info(request, "Nenhuma alteração foi feita.")
            return redirect("movement_list")
        with transaction.atomic():
            movement = form.save()
            FinancialMovementAudit.objects.create(
                user=request.user,
                movement=movement,
                action=FinancialMovementAudit.Action.UPDATED,
                before=before,
                after=movement_snapshot(movement),
            )
        messages.success(request, "Movimentação atualizada; a alteração ficou registrada no histórico.")
        return redirect("movement_list")
    return render(request, "dashboard/movement_form.html", {"form": form, "movement": movement})


@login_required
@require_POST
def movement_cancel(request, movement_id):
    with transaction.atomic():
        movement = get_object_or_404(
            FinancialMovement.objects.select_for_update().filter(user=request.user).exclude(
                status=FinancialMovement.Status.CANCELLED
            ),
            pk=movement_id,
        )
        try:
            movement.goal_contribution
        except GoalContribution.DoesNotExist:
            pass
        else:
            messages.error(request, "Esta transferência pertence a um aporte de objetivo. Edite ou cancele o aporte na página Objetivos.")
            return redirect("goal_list")
        try:
            movement.debt_payment
        except DebtPayment.DoesNotExist:
            pass
        else:
            messages.error(request, "Esta despesa pertence a um pagamento de dívida. Edite ou cancele o pagamento na página Dívidas.")
            return redirect("debt_list")
        before = movement_snapshot(movement)
        movement.status = FinancialMovement.Status.CANCELLED
        movement.save(update_fields=["status", "updated_at"])
        FinancialMovementAudit.objects.create(
            user=request.user,
            movement=movement,
            action=FinancialMovementAudit.Action.CANCELLED,
            before=before,
            after=movement_snapshot(movement),
        )
    messages.success(request, "Movimentação cancelada; o registro foi mantido no histórico.")
    return redirect("movement_list")


@login_required
def movement_history(request, movement_id):
    movement = get_object_or_404(FinancialMovement, user=request.user, pk=movement_id)
    entries = movement.audit_entries.filter(user=request.user)
    return render(request, "dashboard/movement_history.html", {"movement": movement, "entries": entries})
