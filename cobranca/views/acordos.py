from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from cobranca.acordos import excluir_acordo, salvar_acordo
from cobranca.filters import AcordoFilter
from cobranca.models import Acordo, AcordoParcela
from cobranca.serializers import (
    AcordoCreateSerializer,
    AcordoDetalheSerializer,
    AcordoParcelaSerializer,
    AcordoSerializer,
)
from cobranca.services import distribuir_parcela


class AcordoViewSet(ModelViewSet):
    serializer_class = AcordoSerializer
    filterset_class = AcordoFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Acordo.objects.none()
        # Escopo por escritório (via entidade do responsável), como nos demais cadastros
        user = self.request.user
        return (
            Acordo.objects.select_related("responsavel", "responsavel__entidade")
            .prefetch_related("acordo_parcelas", "dividas")
            .filter(responsavel__entidade__escritorio_id=user.escritorio_id)
            .order_by("-data", "id")
        )

    @action(detail=True, methods=["get"])
    def detalhe(self, request, pk=None):
        """Acordo completo para a tela de cadastro (parcelas e dívidas detalhadas)."""
        acordo = self.get_object()
        acordo = (
            Acordo.objects.select_related("responsavel")
            .prefetch_related(
                "acordo_parcelas__baixas",
                "dividas__entidade",
                "dividas__responsavel",
            )
            .get(pk=acordo.pk)
        )
        return Response(AcordoDetalheSerializer(acordo).data)

    def destroy(self, request, *args, **kwargs):
        """Desvincula as dívidas e apaga parcelas e acordo (bloqueado se houver baixas)."""
        excluir_acordo(self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


class AcordoParcelaViewSet(ModelViewSet):
    serializer_class = AcordoParcelaSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AcordoParcela.objects.none()
        return AcordoParcela.objects.filter(
            acordo__responsavel__entidade__escritorio_id=self.request.user.escritorio_id
        ).order_by("vencimento", "id")


class CriarAcordo(APIView):
    """
    Cria o acordo, as parcelas e marca as dívidas (Divida.acordo) em uma única transação.
    Corpo: {responsavelId, data, valorTotal, parcelas: [{dataVencimento, valor, dataPagamento?}], dividaIds}
    """

    def post(self, request):
        serializer = AcordoCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        acordo = salvar_acordo(serializer.validated_data, request.user.escritorio_id)

        return Response(
            {
                "id": acordo.id,
                "mensagem": "Acordo criado com sucesso",
            },
            status=201,
        )


class AtualizarAcordo(APIView):
    """
    Altera um acordo: cabeçalho, substitui as parcelas e ajusta as dívidas vinculadas.
    Mesmo corpo de criar-acordo. Bloqueado se alguma parcela já tiver baixa.
    """

    def put(self, request, acordo_id):
        acordo = get_object_or_404(
            Acordo,
            id=acordo_id,
            responsavel__entidade__escritorio_id=request.user.escritorio_id,
        )

        serializer = AcordoCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        acordo = salvar_acordo(serializer.validated_data, request.user.escritorio_id, acordo)

        return Response({"id": acordo.id, "mensagem": "Acordo atualizado com sucesso"})


class BaixarParcela(APIView):
    def post(self, request):
        parcela_id = request.data.get("parcela_id")

        with transaction.atomic():
            parcela = get_object_or_404(
                AcordoParcela.objects.select_for_update(),
                id=parcela_id,
                acordo__responsavel__entidade__escritorio_id=request.user.escritorio_id,
            )

            if parcela.data_pagamento is not None or parcela.baixas.exists():
                return Response(
                    {"detail": "Esta parcela já foi baixada."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            parcela.data_pagamento = timezone.localdate()
            parcela.save(update_fields=["data_pagamento"])

            distribuir_parcela(parcela)

        return Response(
            {
                "parcela": parcela_id,
                "mensagem": "Baixa efetuada",
            }
        )


class PrimeiraParcelaNaoPagaView(APIView):
    def get(self, request, responsavel_id):
        parcela = AcordoParcela.objects.filter(
            acordo__responsavel_id=responsavel_id,
            acordo__responsavel__entidade__escritorio_id=request.user.escritorio_id,
            data_pagamento=None,
        ).order_by("vencimento").first()

        if not parcela:
            return Response(
                {"detail": "Nenhuma parcela não paga encontrada"},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = AcordoParcelaSerializer(parcela)
        return Response(serializer.data)
