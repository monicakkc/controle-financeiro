import hashlib
import logging

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse


logger = logging.getLogger("finapp.security")


class LoginRateLimitMiddleware:
    """
    Limita tentativas de login em /entrar/ e /admin/login/.

    O contador fica no cache compartilhado (DatabaseCache em produção), então
    vale para todos os workers do gunicorn. Existem dois limites:
    - IP + usuário (LOGIN_RATE_LIMIT_MAX_ATTEMPTS, padrão 5);
    - somente IP (LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS, padrão 20), para impedir
      que um atacante contorne o limite trocando o nome de usuário.

    O IP vem do X-Forwarded-For, confiando apenas no proxy mais próximo
    (TRUSTED_PROXY_COUNT, padrão 1). O Caddy sobrescreve esse cabeçalho, então
    valores enviados pelo cliente não são considerados.
    """

    LOGIN_PATHS = ("/entrar/", "/admin/login/")

    def __init__(self, get_response):
        self.get_response = get_response
        self.enabled = bool(getattr(settings, "LOGIN_RATE_LIMIT_ENABLED", True))
        self.max_attempts = max(
            1, int(getattr(settings, "LOGIN_RATE_LIMIT_MAX_ATTEMPTS", 5))
        )
        self.ip_max_attempts = max(
            1, int(getattr(settings, "LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS", 20))
        )
        self.window_seconds = max(
            1, int(getattr(settings, "LOGIN_RATE_LIMIT_WINDOW_SECONDS", 300))
        )
        self.trusted_proxy_count = max(
            1, int(getattr(settings, "TRUSTED_PROXY_COUNT", 1))
        )

    def __call__(self, request):
        if not (
            self.enabled
            and request.method == "POST"
            and request.path in self.LOGIN_PATHS
        ):
            return self.get_response(request)

        client_ip = self._client_ip(request)
        username = (request.POST.get("username") or "").strip()[:150]

        counters = [(self._key("ip", client_ip), self.ip_max_attempts)]
        if username:
            counters.append(
                (self._key("user", client_ip, username.lower()), self.max_attempts)
            )

        for key, limit in counters:
            attempts = self._attempts(key)
            if attempts >= limit:
                logger.warning(
                    "login bloqueado path=%s ip=%s usuario=%r tentativas=%s limite=%s",
                    request.path,
                    client_ip,
                    username,
                    attempts,
                    limit,
                )
                response = HttpResponse(
                    "Muitas tentativas de login. Tente novamente em alguns minutos.",
                    status=429,
                    content_type="text/plain; charset=utf-8",
                )
                response["Retry-After"] = str(self.window_seconds)
                return response

        response = self.get_response(request)

        # 200 = formulário reexibido (credenciais inválidas) -> conta tentativa.
        if response.status_code == 200:
            for key, _limit in counters:
                self._register_failure(key)
            logger.warning(
                "login falhou path=%s ip=%s usuario=%r",
                request.path,
                client_ip,
                username,
            )
        # 3xx = login aceito -> zera os contadores deste IP/usuário.
        elif response.status_code in (301, 302, 303):
            for key, _limit in counters:
                self._delete(key)
            logger.info(
                "login aceito path=%s ip=%s usuario=%r",
                request.path,
                client_ip,
                username,
            )

        return response

    @staticmethod
    def _attempts(key):
        try:
            return int(cache.get(key, 0) or 0)
        except Exception:
            # Sem cache, o login continua disponível; o bloqueio fica
            # temporariamente desativado e o erro vai para o log.
            logger.warning(
                "cache indisponivel para o limite de login", exc_info=True
            )
            return 0

    def _register_failure(self, key):
        try:
            cache.incr(key)
        except ValueError:
            try:
                cache.add(key, 1, self.window_seconds)
            except Exception:
                logger.warning(
                    "cache indisponivel para o limite de login", exc_info=True
                )
        except Exception:
            logger.warning(
                "cache indisponivel para o limite de login", exc_info=True
            )

    @staticmethod
    def _delete(key):
        try:
            cache.delete(key)
        except Exception:
            logger.warning(
                "cache indisponivel para o limite de login", exc_info=True
            )

    @staticmethod
    def _key(scope, *parts):
        digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
        return f"login_attempts:{scope}:{digest}"

    def _client_ip(self, request):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        chain = [part.strip() for part in forwarded.split(",") if part.strip()]
        if chain:
            index = max(0, len(chain) - self.trusted_proxy_count)
            return chain[index]
        return request.META.get("REMOTE_ADDR", "unknown")
