from django.db import migrations, models


class Migration(migrations.Migration):
    """
    A coluna cobranca_responsavel.obs já existe no banco (criada fora das migrations).
    Esta migration só registra o campo no estado do Django: não executa SQL,
    então o `migrate` não tenta criar a coluna de novo.
    """

    dependencies = [
        ("cobranca", "0032_escritorio_email_escritorio_endereco_escritorio_fone"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="responsavel",
                    name="obs",
                    field=models.TextField(blank=True, null=True),
                ),
            ],
            database_operations=[],
        ),
    ]
