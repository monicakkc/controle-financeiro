from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("dashboard", "0017_csvimportbatch_header_row_number")]

    operations = [
        migrations.AlterField(
            model_name="csvimportbatch",
            name="delimiter",
            field=models.CharField(blank=True, max_length=1),
        ),
        migrations.AddField(
            model_name="csvimportbatch",
            name="file_format",
            field=models.CharField(
                choices=[("csv", "CSV"), ("ofx", "OFX")],
                default="csv",
                max_length=4,
            ),
        ),
    ]
