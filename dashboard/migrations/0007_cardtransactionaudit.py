import uuid

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0006_cardtransaction"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CardTransactionAudit",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("action", models.CharField(choices=[("created", "Criada"), ("updated", "Alterada"), ("cancelled", "Cancelada")], max_length=12)),
                ("before", models.JSONField(blank=True, null=True)),
                ("after", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("transaction", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_entries", to="dashboard.cardtransaction")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_transaction_audit_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddIndex(
            model_name="cardtransactionaudit",
            index=models.Index(fields=["transaction", "created_at"], name="idx_cardtx_audit_created"),
        ),
        migrations.AddIndex(
            model_name="cardtransactionaudit",
            index=models.Index(fields=["user", "created_at"], name="idx_cardtx_audit_user_time"),
        ),
    ]
