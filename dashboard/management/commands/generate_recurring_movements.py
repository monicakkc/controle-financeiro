from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from dashboard.models import RecurringMovement
from dashboard.recurring_services import generate_for_month


class Command(BaseCommand):
    help = "Gera movimentações previstas das recorrências para um mês (idempotente)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--month",
            dest="month",
            default=None,
            help="Mês no formato AAAA-MM. Padrão: mês seguinte ao atual.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Apenas simula, sem gravar nada.",
        )
        parser.add_argument(
            "--username",
            dest="username",
            default=None,
            help="Limita a geração a um único usuário.",
        )

    def handle(self, *args, **options):
        if options["month"]:
            try:
                year_text, month_text = options["month"].split("-")
                year, month = int(year_text), int(month_text)
                if not 1 <= month <= 12:
                    raise ValueError
            except (TypeError, ValueError, AttributeError):
                raise CommandError("Use --month no formato AAAA-MM (ex.: 2027-01).")
        else:
            today = date.today()
            next_month = date(today.year + (today.month == 12), 1 if today.month == 12 else today.month + 1, 1)
            year, month = next_month.year, next_month.month

        users = get_user_model().objects.all()
        if options["username"]:
            users = users.filter(username=options["username"])
            if not users.exists():
                raise CommandError(f"Usuário não encontrado: {options['username']}")

        recurring_users = set(
            RecurringMovement.objects.filter(user__in=users, is_active=True).values_list("user_id", flat=True)
        )
        total_created = 0
        total_skipped = 0
        for user in users:
            if user.pk not in recurring_users:
                continue
            result = generate_for_month(user, year, month, dry_run=options["dry_run"])
            total_created += len(result["created"])
            total_skipped += len(result["skipped"])
            verb = "seriam criadas" if options["dry_run"] else "criadas"
            self.stdout.write(
                f"{user.username}: {len(result['created'])} {verb}, "
                f"{len(result['skipped'])} ignoradas ({month:02d}/{year})"
            )
        suffix = " (simulação, nada foi gravado)" if options["dry_run"] else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"Total: {total_created} movimentações, {total_skipped} ignoradas{suffix}."
            )
        )
