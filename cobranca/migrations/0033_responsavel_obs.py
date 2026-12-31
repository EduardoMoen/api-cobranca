from django.db import migrations, models


def _add_obs_if_missing(apps, schema_editor):
    Responsavel = apps.get_model("cobranca", "Responsavel")
    table_name = Responsavel._meta.db_table
    with schema_editor.connection.cursor() as cursor:
        columns = {
            col.name
            for col in schema_editor.connection.introspection.get_table_description(
                cursor, table_name
            )
        }
    if "obs" not in columns:
        field = models.TextField(blank=True, null=True)
        field.set_attributes_from_name("obs")
        schema_editor.add_field(Responsavel, field)


class Migration(migrations.Migration):
    """
    A coluna cobranca_responsavel.obs já existe no banco de produção (criada fora das migrations).
    Em bancos novos (ex.: testes ou ambiente local), a função acima cria a coluna caso falte;
    em bancos onde ela já existe, não executa alteração.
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
            database_operations=[
                migrations.RunPython(_add_obs_if_missing, migrations.RunPython.noop),
            ],
        ),
    ]
