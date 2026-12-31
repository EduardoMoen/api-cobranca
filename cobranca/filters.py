import django_filters
from django.db.models import Q

from cobranca.models import (
    TipoCobranca,
    PosicaoCheque,
    Alinea,
    Banco,
    Lugar,
    PosicaoContrato,
    Andamento,
    Escritorio,
    Entidade,
    Responsavel,
    Indice,
    TemplateCarta,
)


class BaseNomeFilter(django_filters.FilterSet):
    nome = django_filters.CharFilter(
        field_name="nome",
        lookup_expr="icontains",
        required=False,
    )

    class Meta:
        abstract = True


class TipoCobrancaFilter(BaseNomeFilter):
    class Meta:
        model = TipoCobranca
        fields = ["nome"]


class AlineaFilter(BaseNomeFilter):
    class Meta:
        model = Alinea
        fields = ["nome"]


class BancoFilter(BaseNomeFilter):
    class Meta:
        model = Banco
        fields = ["nome"]


class EscritorioFilter(BaseNomeFilter):
    class Meta:
        model = Escritorio
        fields = ["nome"]


class PosicaoChequeFilter(BaseNomeFilter):
    class Meta:
        model = PosicaoCheque
        fields = ["nome"]


class LugarFilter(BaseNomeFilter):
    class Meta:
        model = Lugar
        fields = ["nome"]


class EntidadeFilter(BaseNomeFilter):
    codigo = django_filters.CharFilter(
        field_name="codigo",
        lookup_expr="icontains",
        required=False,
    )

    class Meta:
        model = Entidade
        fields = ["nome", "codigo"]


class PosicaoContratoFilter(BaseNomeFilter):
    class Meta:
        model = PosicaoContrato
        fields = ["nome"]


class AndamentoFilter(BaseNomeFilter):
    class Meta:
        model = Andamento
        fields = ["nome"]

class ResponsavelFilter(BaseNomeFilter):
    entidade = django_filters.CharFilter(
        field_name="entidade_id",
        required=False,
    )
    cpf = django_filters.CharFilter(
        field_name="cpf",
        required=False,
    )

    class Meta:
        model = Responsavel
        fields = ["nome", "entidade"]


class EscolaFilter(BaseNomeFilter):
    entidade = django_filters.CharFilter(
        field_name="entidade_id",
        required=False,
    )
    codigo = django_filters.CharFilter(
        field_name="codigo",
        lookup_expr="icontains",
        required=False,
    )


class IndiceFilter(django_filters.FilterSet):
    ano = django_filters.NumberFilter(field_name="ano", required=False)
    mes = django_filters.NumberFilter(field_name="mes", required=False)

    class Meta:
        model = Indice
        fields = ["ano", "mes"]


class TemplateCartaFilter(BaseNomeFilter):
    class Meta:
        model = TemplateCarta
        fields = ["nome"]


class DividaFilter(django_filters.FilterSet):
    responsavel = django_filters.CharFilter(
        field_name="responsavel_id",
        required=False
    )
    numeroCobranca = django_filters.CharFilter(
        field_name="numeroCobranca",
        required=False,
    )
    codigo_aluno = django_filters.CharFilter(
        field_name="codigoAluno",
        required=False,
    )
    # Pesquisa da tela de dívida: código do aluno exato OU parte do nome do aluno
    aluno = django_filters.CharFilter(method="filtrar_aluno", required=False)
    ano = django_filters.CharFilter(
        field_name="ano",
        required=False,
    )
    entidade = django_filters.CharFilter(
        field_name="entidade_id",
        required=False,
    )
    so_devedores = django_filters.BooleanFilter(
        method="filtrar_so_devedores",
        required=False,
    )

    def filtrar_so_devedores(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.exclude(
            Q(statusAcordo=True)
            | Q(statusCancelado=True)
            | Q(statusPagoJw=True)
            | Q(statusEstornado=True)
            | Q(valorPago__gt=0)
        )

    def filtrar_aluno(self, queryset, name, value):
        termo = (value or "").strip()
        if not termo:
            return queryset
        filtro = Q(nomeAluno__icontains=termo)
        # Só dígitos: também casa com o código do aluno (comparação exata)
        if termo.isdigit():
            filtro |= Q(codigoAluno=int(termo))
        return queryset.filter(filtro)


class AcordoFilter(django_filters.FilterSet):
    responsavel = django_filters.CharFilter(
        field_name="responsavel_id",
        required=False,
    )
    entidade = django_filters.CharFilter(
        field_name="responsavel__entidade_id",
        required=False,
    )
