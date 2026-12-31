from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from cobranca.filters import DividaFilter
from cobranca.models import Divida, Indice
from cobranca.serializers import DividaListSerializer, DividaSerializer


class DividaViewSet(ModelViewSet):
    serializer_class = DividaSerializer
    filterset_class = DividaFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Divida.objects.none()
        user = self.request.user
        queryset = Divida.objects.select_related(
            "entidade",
            "responsavel",
            "responsavelAtual",
            "escola",
            "posicaoContrato",
            "posicaoCheque",
            "andamento",
            "lugar",
            "acordo",
            "acordo__responsavel",
            "banco",
            "alinea",
            "tipoCobranca",
        ).filter(entidade__escritorio_id=user.escritorio_id).order_by(
            F("nomeAluno").asc(nulls_last=True),
            "dataVencimento",
            "id",
        )

        return queryset

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return DividaListSerializer

        return DividaSerializer

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)

        instance = self.get_queryset().get(pk=response.data["id"])
        serializer = DividaListSerializer(instance, context={"request": request})

        return Response(serializer.data, status=response.status_code)

    def perform_update(self, serializer):
        serializer.save(
            alterado_por=self.request.user,
        )

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)

        instance = self.get_queryset().get(pk=response.data["id"])
        serializer = DividaListSerializer(instance, context={"request": request})

        return Response(serializer.data, status=response.status_code)

    def _buscar_indice(self, indices, ano, mes):
        valor = 0
        for indice in indices:
            if (indice.ano < ano) or (indice.ano == ano and indice.mes <= mes):
                valor = indice.indice
            else:
                break

        return valor

    @action(
        detail=True,
        methods=["post"],
        url_path=r"calculado/(?P<honorarios>\d+)",
    )
    def calculado(self, request, pk=None, honorarios=None):
        valor_multa = Decimal(2)
        valor_juros = Decimal(1)
        valor_honorarios = Decimal(honorarios)

        dividas = list(self.get_queryset().filter(responsavel_id=pk))

        indices = list(Indice.objects.all().order_by("ano", "mes"))
        hoje = timezone.localdate()

        with transaction.atomic():
            for divida in dividas:
                divida.dataInicioJuro = divida.dataVencimento
                divida.dataAcertoJw = hoje

                divida.numeroDias = (divida.dataAcertoJw - divida.dataInicioJuro).days

                divida.mesInicioCorrecao = divida.dataInicioJuro.month
                divida.anoInicioCorrecao = divida.dataInicioJuro.year
                divida.indiceInicial = self._buscar_indice(
                    indices,
                    divida.anoInicioCorrecao,
                    divida.mesInicioCorrecao,
                )
                if not divida.indiceInicial:
                    raise ValidationError(
                        {
                            "detail": (
                                f"Índice inicial não encontrado para "
                                f"{divida.mesInicioCorrecao:02d}/{divida.anoInicioCorrecao}."
                            )
                        }
                    )

                divida.mesFimCorrecao = divida.dataAcertoJw.month
                divida.anoFimCorrecao = divida.dataAcertoJw.year
                divida.indiceFinal = self._buscar_indice(
                    indices,
                    divida.anoFimCorrecao,
                    divida.mesFimCorrecao,
                )

                valor_base = divida.valor_efetivo
                divida.valorCorrigido = valor_base / divida.indiceInicial * divida.indiceFinal

                divida.percentualMulta = valor_multa
                divida.valorMultaJw = divida.percentualMulta * valor_base / 100

                divida.percentualJuros = valor_juros
                divida.valorJuroJw = (
                    divida.valorCorrigido * divida.numeroDias * divida.percentualJuros / 100 / 30
                )

                divida.valorSubtotal = divida.valorCorrigido + divida.valorMultaJw + divida.valorJuroJw

                divida.percentualHonorarios = valor_honorarios
                divida.valorHonorarios = divida.valorSubtotal * divida.percentualHonorarios / 100

                divida.valorTotal = divida.valorSubtotal + divida.valorHonorarios

                divida.save()

        serializer = DividaListSerializer(dividas, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def zerado(self, request, pk=None):
        dividas = self.get_queryset().filter(responsavel_id=pk)
        dividas.update(percentualJuros=Decimal("0"))
        serializer = DividaListSerializer(dividas, many=True)
        return Response(serializer.data)
