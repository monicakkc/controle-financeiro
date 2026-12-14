import re
from urllib.parse import urlparse

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()
STRONG_PASSWORD = "SenhaForte#2026"


class RegistrationTests(TestCase):
    def setUp(self):
        self.other = User.objects.create_user(
            username="conta-existente",
            email="ocupado@example.com",
            password=STRONG_PASSWORD,
        )

    def test_login_page_links_to_register_and_password_reset(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("register"))
        self.assertContains(response, reverse("password_reset"))
        self.assertContains(response, "Esqueci minha senha")
        self.assertContains(response, "Criar conta")

    def test_register_page_shows_basic_fields(self):
        response = self.client.get(reverse("register"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Crie sua conta")
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'name="password1"')
        self.assertContains(response, 'name="password2"')

    def test_register_creates_user_and_logs_in(self):
        response = self.client.post(reverse("register"), {
            "username": "nova-pessoa",
            "email": "Nova@Example.com",
            "password1": STRONG_PASSWORD,
            "password2": STRONG_PASSWORD,
        })

        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username="nova-pessoa")
        self.assertEqual(user.email, "nova@example.com")
        self.assertTrue(user.check_password(STRONG_PASSWORD))

        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.status_code, 200)

    def test_register_rejects_duplicate_email_case_insensitive(self):
        response = self.client.post(reverse("register"), {
            "username": "outra-pessoa",
            "email": "OCUPADO@example.com",
            "password1": STRONG_PASSWORD,
            "password2": STRONG_PASSWORD,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "já está cadastrado")
        self.assertFalse(User.objects.filter(username="outra-pessoa").exists())

    def test_register_rejects_weak_password(self):
        response = self.client.post(reverse("register"), {
            "username": "senha-fraca",
            "email": "fraca@example.com",
            "password1": "1234",
            "password2": "1234",
        })

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="senha-fraca").exists())


class ProfileEditTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="dona-conta",
            email="velho@example.com",
            password=STRONG_PASSWORD,
        )
        self.other = User.objects.create_user(
            username="outra-conta",
            email="da-outra@example.com",
            password=STRONG_PASSWORD,
        )

    def test_profile_requires_login(self):
        response = self.client.get(reverse("profile_edit"))
        self.assertEqual(response.status_code, 302)

    def test_edit_updates_name_and_recovery_email(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("profile_edit"), {
            "first_name": "Maria",
            "last_name": "Silva",
            "email": "NovoEmail@Example.com",
        })

        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertEqual(self.user.first_name, "Maria")
        self.assertEqual(self.user.last_name, "Silva")
        self.assertEqual(self.user.email, "novoemail@example.com")

        page = self.client.get(reverse("profile_edit"))
        self.assertContains(page, "Meu cadastro")
        self.assertContains(page, "dona-conta")

    def test_edit_rejects_email_of_another_user(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("profile_edit"), {
            "first_name": "",
            "last_name": "",
            "email": "DA-OUTRA@example.com",
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "já está cadastrado")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "velho@example.com")


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PasswordResetFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="esquecida",
            email="recuperacao@example.com",
            password="SenhaAntiga#2026",
        )

    def test_full_reset_flow_with_simulated_email(self):
        response = self.client.post(reverse("password_reset"), {"email": "recuperacao@example.com"})
        self.assertRedirects(response, reverse("password_reset_done"))

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["recuperacao@example.com"])
        path_match = re.search(r"(/senha/recuperar/\S+)", message.body)
        self.assertIsNotNone(path_match)
        reset_path = path_match.group(1)

        # O link válido redireciona para a URL "set-password" (token na sessão).
        confirm_redirect = self.client.get(reset_path)
        self.assertEqual(confirm_redirect.status_code, 302)
        set_password_path = urlparse(confirm_redirect.url).path

        confirm_page = self.client.get(set_password_path)
        self.assertEqual(confirm_page.status_code, 200)
        self.assertContains(confirm_page, "Crie uma nova senha")

        done = self.client.post(set_password_path, {
            "new_password1": "SenhaNovaForte#2027",
            "new_password2": "SenhaNovaForte#2027",
        })
        self.assertRedirects(done, reverse("password_reset_complete"))

        self.assertTrue(self.client.login(username="esquecida", password="SenhaNovaForte#2027"))
        self.client.logout()
        self.assertFalse(self.client.login(username="esquecida", password="SenhaAntiga#2026"))

    def test_unknown_email_sends_nothing_but_redirects_done(self):
        response = self.client.post(reverse("password_reset"), {"email": "ninguem@example.com"})

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_invalid_token_shows_expired_message(self):
        response = self.client.get(
            reverse("password_reset_confirm", kwargs={"uidb64": "invalid", "token": "invalid-token"})
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Link inválido ou expirado")
