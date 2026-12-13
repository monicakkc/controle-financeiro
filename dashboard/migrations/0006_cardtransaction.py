import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("dashboard", "0005_paymentcard"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CardTransaction",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("description", models.CharField(max_length=240)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=14, validators=[MinValueValidator(Decimal("0.01"))])),
                ("purchase_date", models.DateField()),
                ("status", models.CharField(choices=[("planned", "Previsão"), ("confirmed", "Realizada"), ("cancelled", "Cancelada")], max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("card", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="transactions", to="dashboard.paymentcard")),
                ("category", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="card_transactions", to="dashboard.category")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="card_transactions", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-purchase_date", "description"]},
        ),
        migrations.AddIndex(
            model_name="cardtransaction",
            index=models.Index(fields=["user", "purchase_date", "status"], name="idx_cardtx_user_date_state"),
        ),
        migrations.AddIndex(
            model_name="cardtransaction",
            index=models.Index(fields=["user", "category", "purchase_date"], name="idx_cardtx_user_cat_date"),
        ),
        migrations.AddConstraint(
            model_name="cardtransaction",
            constraint=models.CheckConstraint(condition=models.Q(amount__gt=0), name="ck_cardtx_amount_positive"),
        ),
    ]
