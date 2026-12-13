from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0014_debtpayment")]

    operations = [
        migrations.AddField(
            model_name="debt",
            name="payoff_quote",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                max_digits=14,
                null=True,
                validators=[MinValueValidator(Decimal("0.01"))],
            ),
        ),
        migrations.AddField(
            model_name="debt",
            name="quote_remaining_installments",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name="debt",
            constraint=models.CheckConstraint(
                condition=models.Q(payoff_quote__isnull=True) | models.Q(payoff_quote__gt=0),
                name="ck_debt_quote_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="debt",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(payoff_quote__isnull=True, quote_remaining_installments__isnull=True)
                    | models.Q(payoff_quote__isnull=False, quote_remaining_installments__gt=0)
                ),
                name="ck_debt_quote_pair",
            ),
        ),
    ]
