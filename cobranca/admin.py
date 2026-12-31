from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from cobranca.models import (
    Usuario,
    Escritorio,
    Responsavel,
    Entidade,
    Escola,
    Divida,
    ResponsavelImportacao,
    BoletoImportacao,
    TelefoneImportacao,
    Indice,
    Lugar,
    Andamento,
    PosicaoCheque,
    PosicaoContrato,
    Banco, Acordo, AcordoParcela, Baixa, TemplateCarta
)


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Escritório", {"fields": ("escritorio",)}),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Escritório", {"fields": ("escritorio",)}),
    )

    def get_form(self, request, obj=None, **kwargs):
        """
        O campo username do Django vem com autocomplete="username": o gerenciador de senhas
        do navegador preenchia ali o login de quem está usando o admin, trocando o username
        do usuário em edição. Desliga o preenchimento automático nas telas de criar e editar.
        """
        form = super().get_form(request, obj, **kwargs)
        campo = form.base_fields.get("username")
        if campo is not None:
            campo.widget.attrs["autocomplete"] = "off"
        return form

@admin.register(Escritorio)
class EscritorioAdmin(admin.ModelAdmin):
    list_display = ("id", "nome", "endereco", "fone", "email")

@admin.register(Responsavel)
class ResponsavelAdmin(admin.ModelAdmin):
    list_display = ("id", "nome", "entidade")
    list_filter = ["entidade"]
    search_fields = ["nome", "cpf", "entidade__nome"]

@admin.register(Entidade)
class EntidadeAdmin(admin.ModelAdmin):
    list_display = ("id", "codigo", "nome", "escritorio")


@admin.register(Escola)
class EscolaAdmin(admin.ModelAdmin):
    list_display = ("id", "codigo", "nome", "entidade")


@admin.register(Divida)
class DividaAdmin(admin.ModelAdmin):
    list_display = ("id", "numeroCobranca", "entidade")
    list_filter = ["entidade"]
    search_fields = ["numeroCobranca", "entidade__nome"]


@admin.register(ResponsavelImportacao)
class ResponsavelImportacaoAdmin(admin.ModelAdmin):
    list_display = ["nome","cpf", "rg"]

@admin.register(BoletoImportacao)
class BoletoImportacaoAdmin(admin.ModelAdmin):
    list_display = ["codigo_carne", "valor", "responsavel"]
    list_filter = ["responsavel"]

@admin.register(TelefoneImportacao)
class TelefoneImportacaoAdmin(admin.ModelAdmin):
    list_display = ["responsavel", "numero", "descricao"]

@admin.register(Indice)
class IndiceAdmin(admin.ModelAdmin):
    list_display = ["ano", "mes", "indice"]
    list_filter = ["ano", "mes", "indice"]

@admin.register(Lugar)
class LugarAdmin(admin.ModelAdmin):
    list_display = ["id", "nome", "escritorio"]

@admin.register(Andamento)
class AndamentoAdmin(admin.ModelAdmin):
    list_display = ["id", "nome", "escritorio"]

@admin.register(PosicaoCheque)
class PosicaoChequeAdmin(admin.ModelAdmin):
    list_display = ["id", "nome", "escritorio"]

@admin.register(PosicaoContrato)
class PosicaoContratoAdmin(admin.ModelAdmin):
    list_display = ["id", "nome", "escritorio"]

@admin.register(Banco)
class BancoAdmin(admin.ModelAdmin):
    list_display = ["id", "nome"]

@admin.register(Acordo)
class AcordoAdmin(admin.ModelAdmin):
    list_display = ["responsavel", "data", "valor"]

@admin.register(AcordoParcela)
class AcordoParcelaAdmin(admin.ModelAdmin):
    list_display = ["valor", "vencimento"]

@admin.register(Baixa)
class BaixaAdmin(admin.ModelAdmin):
    list_display = ["parcela", "divida", "valor", "criado_em"]


@admin.register(TemplateCarta)
class TemplateCartaAdmin(admin.ModelAdmin):
    list_display = ("id", "nome", "escritorio", "atualizado_em")
    list_filter = ["escritorio"]
    search_fields = ["nome"]
