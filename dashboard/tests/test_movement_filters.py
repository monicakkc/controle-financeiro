from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from dashboard.models import Category, FinancialAccount, FinancialMovement


class MovementFilterTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="filter-owner", password="qa-test-password")
        self.other = User.objects.create_user(username="filter-other", password="qa-test-password")
        self.checking = FinancialAccount.objects.create(
            user=self.owner,
            name="Conta corrente QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("500.00"),
            opening_date=date(2026, 1, 1),
        )
        self.savings = FinancialAccount.objects.create(
            user=self.owner,
            name="Reserva QA",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.food = Category.objects.create(
            user=self.owner, name="Mercado QA", kind=Category.Kind.EXPENSE
        )
        self.salary = Category.objects.create(
            user=self.owner, name="Salário QA", kind=Category.Kind.INCOME
        )
        self.other_account = FinancialAccount.objects.create(
            user=self.other,
            name="Conta do outro",
            account_type=FinancialAccount.AccountType.BANK,
            opening_balance=Decimal("0.00"),
            opening_date=date(2026, 1, 1),
        )
        self.other_category = Category.objects.create(
            user=self.other, name="Categoria do outro", kind=Category.Kind.EXPENSE
        )
        self.client.force_login(self.owner)

    def _movement(self, **overrides):
        data = {
            "user": self.owner,
            "description": "Compra QA",
            "amount": Decimal("10.00"),
            "movement_type": FinancialMovement.MovementType.EXPENSE,
            "status": FinancialMovement.Status.CONFIRMED,
            "source": FinancialMovement.Source.MANUAL,
            "competence_date": date(2026, 12, 10),
            "account": self.checking,
            "category": self.food,
        }
        data.update(overrides)
        return FinancialMovement.objects.create(**data)

    def _ids(self, response):
        return {movement.pk for movement in response.context["movements"]}

    def test_search_covers_description_original_and_normalized_text(self):
        alfa = self._movement(description="Mercado Alfa")
        beta = self._movement(description="Compra comum", normalized_description="mercado beta")
        gama = self._movement(description="Recebimento", original_description="Pagamento XYZ")
        self._movement(description="Farmácia")

        response = self.client.get(reverse("movement_list"), {"q": "alfa"})
        self.assertEqual(self._ids(response), {alfa.pk})

        response = self.client.get(reverse("movement_list"), {"q": "beta"})
        self.assertEqual(self._ids(response), {beta.pk})

        response = self.client.get(reverse("movement_list"), {"q": "xyz"})
        self.assertEqual(self._ids(response), {gama.pk})

    def test_each_filter_narrows_the_list_independently(self):
        income = self._movement(
            description="Salário", movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary, amount=Decimal("300.00"),
        )
        expense = self._movement(description="Mercado", category=self.food)
        savings_expense = self._movement(description="Conta reserva", account=self.savings)
        transfer = self._movement(
            description="Aporte interno", movement_type=FinancialMovement.MovementType.TRANSFER,
            account=self.checking, destination_account=self.savings, category=None,
            amount=Decimal("50.00"),
        )
        planned = self._movement(description="Previsto", status=FinancialMovement.Status.PLANNED)
        imported = self._movement(description="Importado", source=FinancialMovement.Source.IMPORT)

        self.assertEqual(
            self._ids(self.client.get(reverse("movement_list"), {"tipo": "income"})), {income.pk}
        )
        self.assertEqual(
            self._ids(self.client.get(reverse("movement_list"), {"conta": self.checking.pk})),
            {income.pk, expense.pk, transfer.pk, planned.pk, imported.pk},
        )
        self.assertEqual(
            self._ids(self.client.get(reverse("movement_list"), {"conta": self.savings.pk})),
            {savings_expense.pk, transfer.pk},
        )
        self.assertEqual(
            self._ids(self.client.get(reverse("movement_list"), {"categoria": self.food.pk})),
            {expense.pk, savings_expense.pk, planned.pk, imported.pk},
        )
        self.assertEqual(
            self._ids(self.client.get(reverse("movement_list"), {"situacao": "planned"})), {planned.pk}
        )
        self.assertEqual(
            self._ids(self.client.get(reverse("movement_list"), {"origem": "import"})), {imported.pk}
        )

    def test_date_range_and_combination_with_totals(self):
        inside = self._movement(description="Dentro", competence_date=date(2026, 12, 5))
        self._movement(description="Fora", competence_date=date(2026, 11, 30))
        self._movement(
            description="Receita", movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary, amount=Decimal("100.00"),
        )
        self._movement(
            description="Transferência", movement_type=FinancialMovement.MovementType.TRANSFER,
            account=self.checking, destination_account=self.savings, category=None, amount=Decimal("50.00"),
        )

        response = self.client.get(
            reverse("movement_list"),
            {"de": "2026-12-01", "ate": "2026-12-31", "tipo": "expense"},
        )
        self.assertEqual(self._ids(response), {inside.pk})
        self.assertEqual(response.context["result_count"], 1)
        self.assertEqual(response.context["result_expenses"], Decimal("10.00"))
        self.assertEqual(response.context["result_entries"], Decimal("0.00"))
        self.assertEqual(response.context["result_transfers"], Decimal("0.00"))

    def test_invalid_date_range_reports_error_and_does_not_filter(self):
        self._movement(description="Filtro inválido")

        response = self.client.get(
            reverse("movement_list"), {"de": "2026-12-31", "ate": "2026-12-01"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["filters_applied"])
        self.assertEqual(response.context["result_count"], 1)
        self.assertContains(response, "A data final precisa ser igual ou posterior à inicial.")

    def test_invalid_parameters_do_not_break_the_page(self):
        self._movement(description="Parâmetro inválido")

        for params in ({"conta": "nao-e-uuid"}, {"de": "2026-13-40"}, {"tipo": "inexistente"}):
            response = self.client.get(reverse("movement_list"), params)
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.context["filters_applied"])

    def test_pagination_keeps_the_active_filters(self):
        for index in range(51):
            self._movement(description=f"Despesa {index:02d}")
        self._movement(
            description="Receita fora do filtro", movement_type=FinancialMovement.MovementType.INCOME,
            category=self.salary,
        )

        response = self.client.get(reverse("movement_list"), {"tipo": "expense"})
        self.assertEqual(len(response.context["movements"]), 50)
        self.assertEqual(response.context["page_obj"].paginator.num_pages, 2)
        self.assertContains(response, "tipo=expense&page=2")

        second = self.client.get(reverse("movement_list"), {"tipo": "expense", "page": 2})
        self.assertEqual(len(second.context["movements"]), 1)

    def test_other_user_data_is_hidden_and_filter_choices_are_scoped(self):
        from django.utils import timezone

        own = self._movement(
            description="Minha despesa",
            competence_date=timezone.localdate().replace(day=10),
        )
        other_movement = FinancialMovement.objects.create(
            user=self.other,
            description="Despesa do outro",
            amount=Decimal("99.00"),
            movement_type=FinancialMovement.MovementType.EXPENSE,
            status=FinancialMovement.Status.CONFIRMED,
            source=FinancialMovement.Source.MANUAL,
            competence_date=date(2026, 12, 10),
            account=self.other_account,
            category=self.other_category,
        )

        # Sem parâmetros, a lista redireciona para o mês corrente (padrão novo).
        response = self.client.get(reverse("movement_list"), follow=True)
        self.assertEqual(self._ids(response), {own.pk})
        self.assertNotContains(response, other_movement.description)

        form = response.context["filter_form"]
        self.assertEqual(list(form.fields["conta"].queryset), [self.checking, self.savings])
        self.assertEqual(list(form.fields["categoria"].queryset), [self.food, self.salary])

        response = self.client.get(reverse("movement_list"), {"conta": self.other_account.pk})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["filters_applied"])
        self.assertNotContains(response, other_movement.description)

    def test_bare_list_redirects_to_current_month_and_todos_shows_all(self):
        from calendar import monthrange

        from django.utils import timezone

        today = timezone.localdate()
        first = today.replace(day=1)
        last = today.replace(day=monthrange(today.year, today.month)[1])
        this_month = self._movement(description="Este mês", competence_date=today.replace(day=10))
        last_month = self._movement(description="Mês passado", competence_date=first.fromordinal(first.toordinal() - 1))

        response = self.client.get(reverse("movement_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"de={first.isoformat()}", response.url)
        self.assertIn(f"ate={last.isoformat()}", response.url)

        followed = self.client.get(reverse("movement_list"), follow=True)
        self.assertEqual(self._ids(followed), {this_month.pk})

        everything = self.client.get(reverse("movement_list"), {"todos": "1"})
        self.assertEqual(everything.status_code, 200)
        self.assertEqual(self._ids(everything), {this_month.pk, last_month.pk})

    def test_list_is_sorted_ascending_by_date(self):
        from django.utils import timezone

        today = timezone.localdate()
        older = self._movement(description="Antigo", competence_date=today.replace(day=2))
        newer = self._movement(description="Novo", competence_date=today.replace(day=20))

        response = self.client.get(reverse("movement_list"), {"todos": "1"})
        movements = list(response.context["movements"])
        self.assertEqual([m.pk for m in movements], [older.pk, newer.pk])

    def test_budget_shortcut_prefills_movement_form(self):
        from decimal import Decimal as D

        response = self.client.get(reverse("movement_create"), {
            "categoria": str(self.food.pk), "valor": "321.45", "mes": 3, "ano": 2027,
        })
        self.assertEqual(response.status_code, 200)
        initial = response.context["form"].initial
        self.assertEqual(initial["category"], self.food.pk)
        self.assertEqual(initial["movement_type"], FinancialMovement.MovementType.EXPENSE)
        self.assertEqual(initial["amount"], D("321.45"))
        self.assertEqual(initial["competence_date"], date(2027, 3, 1))

        # Categoria de outro usuário é ignorada (sem erro).
        response = self.client.get(reverse("movement_create"), {"categoria": str(self.other_category.pk)})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("category", response.context["form"].initial)
