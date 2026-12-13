from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse


class LoginRateLimitMiddleware:
    """
    Proteção simples contra força bruta na tela de login.

    Limita as tentativas de POST em /entrar/ por IP + usuário informado.
    Configurável via variáveis de ambiente:
    - LOGIN_RATE_LIMIT_ENABLED: "true" para ativar (padrão: true)
    - LOGIN_RATE_LIMIT_MAX_ATTEMPTS: máximo de tentativas por janela (padrão: 5)
    - LOGIN_RATE_LIMIT_WINDOW_SECONDS: duração da janela em segundos (padrão: 300 = 5 min)
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.enabled = bool(getattr(settings, "LOGIN_RATE_LIMIT_ENABLED", True))
        self.max_attempts = int(getattr(settings, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 5))
        self.window_seconds = int(getattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300))

    def __call__(self, request):
        if not (self.enabled and request.method == "POST" and request.path == "/entrar/"):
            return self.get_response(request)

        cache_key = self._cache_key(request)
        attempts = cache.get(cache_key, 0)
        if attempts >= self.max_attempts:
            response = HttpResponse(
                "Muitas tentativas de login. Tente novamente em alguns minutos.",
                status=429,
                content_type="text/plain; charset=utf-8",
            )
            response["Retry-After"] = str(self.window_seconds)
            return response

        response = self.get_response(request)

        # 200 = formulário de login reexibido (credenciais inválidas) -> conta tentativa.
        if response.status_code == 200:
            cache.set(cache_key, attempts + 1, self.window_seconds)
        # 302 = login bem-sucedido -> zera o contador.
        elif response.status_code in (301, 302, 303):
            cache.delete(cache_key)

        return response

    def _cache_key(self, request):
        username = request.POST.get("username", "")
        return f"login_attempts:{self._client_ip(request)}:{username}"

    @staticmethod
    def _client_ip(request):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.META.get("REMOTE_ADDR", "unknown")
