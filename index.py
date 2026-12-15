"""Entrypoint WSGI para a demo serverless (Vercel). Na VM, quem serve é o
gunicorn via finapp/wsgi.py — este arquivo não é usado lá."""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finapp.settings")

from django.core.wsgi import get_wsgi_application

app = get_wsgi_application()
