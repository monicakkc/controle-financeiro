from django.conf import settings
from django.contrib import admin
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import get_resolver

from dashboard.middleware import LoginRateLimitMiddleware


class LoginRateLimitMiddlewareTests(TestCase):
    def setUp(self):
        cache.clear()
        self.factory = RequestFactory()

    def _middleware(self, status=200):
        def get_response(request):
            return HttpResponse(status=status)

        return LoginRateLimitMiddleware(get_response)

    def _request(self, path="/entrar/", username="ana", ip="192.0.2.10", forwarded=None):
        request = self.factory.post(
            path, {"username": username, "password": "segredo"}
        )
        request.META["REMOTE_ADDR"] = ip
        if forwarded is not None:
            request.META["HTTP_X_FORWARDED_FOR"] = forwarded
        return request

    def test_blocks_sixth_attempt_for_same_ip_and_user(self):
        middleware = self._middleware()

        for _ in range(5):
            self.assertEqual(middleware(self._request()).status_code, 200)

        response = middleware(self._request())

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "300")

    def test_blocks_sixth_attempt_on_admin_login(self):
        middleware = self._middleware()

        for _ in range(5):
            middleware(self._request(path="/admin/login/"))

        self.assertEqual(
            middleware(self._request(path="/admin/login/")).status_code, 429
        )

    @override_settings(LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS=3)
    def test_ip_limit_blocks_username_rotation(self):
        middleware = self._middleware()

        for index in range(3):
            response = middleware(self._request(username=f"user{index}"))
            self.assertEqual(response.status_code, 200)

        self.assertEqual(middleware(self._request(username="user3")).status_code, 429)

    def test_successful_login_resets_counters(self):
        middleware = self._middleware()

        for _ in range(4):
            middleware(self._request())

        success = LoginRateLimitMiddleware(
            lambda request: HttpResponse(status=302)
        )
        self.assertEqual(success(self._request()).status_code, 302)

        for _ in range(4):
            self.assertEqual(middleware(self._request()).status_code, 200)
        self.assertEqual(middleware(self._request()).status_code, 200)
        self.assertEqual(middleware(self._request()).status_code, 429)

    def test_uses_last_forwarded_ip(self):
        middleware = self._middleware()

        for _ in range(5):
            middleware(self._request(forwarded="203.0.113.9, 192.0.2.10"))

        # O IP real (último da cadeia) também é usado quando o cabeçalho falta.
        self.assertEqual(middleware(self._request(forwarded=None)).status_code, 429)

    def test_logs_blocked_attempt(self):
        middleware = self._middleware()

        for _ in range(5):
            middleware(self._request())

        with self.assertLogs("finapp.security", level="WARNING") as logs:
            middleware(self._request())

        self.assertTrue(any("login bloqueado" in line for line in logs.output))


class AdminHardeningTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def _request(self, user):
        request = self.factory.get("/admin/")
        request.user = user
        return request

    def test_admin_is_disabled_by_default(self):
        self.assertFalse(settings.ENABLE_ADMIN)
        patterns = [str(pattern.pattern) for pattern in get_resolver().url_patterns]
        self.assertNotIn("admin/", patterns)

    def test_admin_returns_404_when_disabled(self):
        if settings.ENABLE_ADMIN:
            self.skipTest("admin habilitado neste ambiente")

        self.assertEqual(self.client.get("/admin/").status_code, 404)

    def test_only_superuser_can_access_admin_site(self):
        anonymous = User()
        staff = User(is_staff=True, is_active=True)
        superuser = User(is_superuser=True, is_staff=True, is_active=True)

        self.assertFalse(admin.site.has_permission(self._request(anonymous)))
        self.assertFalse(admin.site.has_permission(self._request(staff)))
        self.assertTrue(admin.site.has_permission(self._request(superuser)))

    def test_financial_models_are_read_only(self):
        request = self._request(
            User(is_superuser=True, is_staff=True, is_active=True)
        )
        models = [
            model
            for model in admin.site._registry
            if model._meta.app_label == "dashboard"
        ]

        self.assertTrue(models)
        for model in models:
            model_admin = admin.site._registry[model]
            self.assertFalse(model_admin.has_add_permission(request), model.__name__)
            self.assertFalse(
                model_admin.has_change_permission(request), model.__name__
            )
            self.assertFalse(
                model_admin.has_delete_permission(request), model.__name__
            )


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"]
)
class PasswordChangeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="ana", password="senha-antiga-123"
        )

    def test_requires_login(self):
        response = self.client.get("/senha/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/entrar/", response["Location"])

    def test_changes_password_and_keeps_current_session(self):
        self.client.force_login(self.user)

        self.assertEqual(self.client.get("/senha/").status_code, 200)

        response = self.client.post(
            "/senha/",
            {
                "old_password": "senha-antiga-123",
                "new_password1": "senha-nova-456",
                "new_password2": "senha-nova-456",
            },
        )

        self.assertRedirects(response, "/senha/alterada/")
        self.assertIsNotNone(
            authenticate(username="ana", password="senha-nova-456")
        )
        self.assertIsNone(authenticate(username="ana", password="senha-antiga-123"))
        self.assertEqual(self.client.get("/").status_code, 200)
