from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0016_csvimportcategoryrule")]

    operations = [
        migrations.AddField(
            model_name="csvimportbatch",
            name="header_row_number",
            field=models.PositiveIntegerField(default=1),
        ),
    ]
