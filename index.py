"""Entrypoint WSGI para a demo serverless (Vercel). Na VM, quem serve é o
gunicorn via finapp/wsgi.py — este arquivo não é usado lá."""
import os
from urllib.parse import urlparse

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finapp.settings")

from django.core.wsgi import get_wsgi_application

_wsgi_app = get_wsgi_application()


def _application(environ, start_response):
    # Se o roteamento entregar o caminho do próprio entrypoint, restaura o
    # caminho original da requisição (quando disponível no environ).
    path = environ.get("PATH_INFO", "")
    if path in {"/index.py", "/api/index.py"}:
        for key in ("REQUEST_URI", "RAW_URI", "ORIGINAL_PATH", "HTTP_X_ORIGINAL_URL"):
            original = environ.get(key)
            if original:
                environ = {**environ, "PATH_INFO": urlparse(original).path or "/"}
                break
    return _wsgi_app(environ, start_response)


app = _application
