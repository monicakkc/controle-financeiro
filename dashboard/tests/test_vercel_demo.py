"""Preparação da demo pública no Vercel (DATABASE_URL, modo demo, seed)."""
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from dashboard.management.commands.seed_demo import DEMO_PASSWORD, DEMO_USERNAME
from dashboard.models import FinancialAccount, FinancialMovement
from finapp.settings import _database_from_url


class DatabaseUrlTests(TestCase):
    def test_postgres_url_with_sslmode_require_by_default(self):
        config = _database_from_url("postgresql://user:p%40ss@db.example.com:6543/mydb")
        self.assertEqual(config["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(config["NAME"], "mydb")
        self.assertEqual(config["USER"], "user")
        self.assertEqual(config["PASSWORD"], "p@ss")
        self.assertEqual(config["HOST"], "db.example.com")
        self.assertEqual(config["PORT"], "6543")
        self.assertEqual(config["OPTIONS"], {"sslmode": "require"})
        self.assertEqual(config["CONN_MAX_AGE"], 0)

    def test_sqlite_url(self):
        config = _database_from_url("sqlite:///tmp/demo.sqlite3")
        self.assertEqual(config["ENGINE"], "django.db.backends.sqlite3")
        self.assertEqual(config["NAME"], "tmp/demo.sqlite3")

    def test_unknown_scheme_raises(self):
        with self.assertRaises(RuntimeError):
            _database_from_url("oracle://example/db")


@override_settings(ALLOW_REGISTRATION=False, DEMO_MODE=True)
class DemoModeTests(TestCase):
    def test_registration_is_blocked_and_creates_nothing(self):
        response = self.client.get(reverse("register"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

        response = self.client.post(reverse("register"), {
            "username": "invasor", "email": "invasor@example.com",
            "password1": "SenhaForte#2026", "password2": "SenhaForte#2026",
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(get_user_model().objects.filter(username="invasor").exists())

    def test_login_page_shows_demo_credentials(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, "Modo demonstração")
        self.assertContains(response, DEMO_USERNAME)
        self.assertNotContains(response, "Criar conta")


class SeedDemoTests(TestCase):
    def test_seed_demo_is_idempotent_and_login_works(self):
        call_command("seed_demo")
        call_command("seed_demo")
        user = get_user_model().objects.get(username=DEMO_USERNAME)
        self.assertEqual(FinancialAccount.objects.filter(user=user).count(), 2)
        movements_after_two_runs = FinancialMovement.objects.filter(user=user).count()
        self.assertGreater(movements_after_two_runs, 0)

        call_command("seed_demo")
        self.assertEqual(FinancialMovement.objects.filter(user=user).count(), movements_after_two_runs)

        self.client.force_login(user)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Conta Principal")
