from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from cobranca.filters import (
    AlineaFilter,
    AndamentoFilter,
    BancoFilter,
    EntidadeFilter,
    EscolaFilter,
    EscritorioFilter,
    IndiceFilter,
    LugarFilter,
    PosicaoChequeFilter,
    PosicaoContratoFilter,
    ResponsavelFilter,
    TemplateCartaFilter,
    TipoCobrancaFilter,
)
from cobranca.models import (
    Alinea,
    Andamento,
    Banco,
    Entidade,
    Escola,
    Escritorio,
    Indice,
    Lugar,
    PosicaoCheque,
    PosicaoContrato,
    Responsavel,
    TemplateCarta,
    TipoCobranca,
)
from cobranca.permissions import IsSuperUser, IsSuperUserOrReadOnly
from cobranca.serializers import (
    AlineaSerializer,
    AndamentoSerializer,
    BancoSerializer,
    EntidadeSerializer,
    EscolaListSerializer,
    EscolaSerializer,
    EscritorioSerializer,
    IndiceSerializer,
    LugarSerializer,
    PosicaoChequeSerializer,
    PosicaoContratoSerializer,
    ResponsavelListSerializer,
    ResponsavelSerializer,
    TemplateCartaSerializer,
    TipoCobrancaSerializer,
)


class EscritorioScopedMixin:
    """Força o escritório do usuário logado ao criar ou atualizar registros."""

    def _get_escritorio_or_deny(self):
        if not self.request.user.escritorio_id:
            raise PermissionDenied("Usuário não está vinculado a um escritório.")
        return self.request.user.escritorio

    def perform_create(self, serializer):
        serializer.save(escritorio=self._get_escritorio_or_deny())

    def perform_update(self, serializer):
        serializer.save(escritorio=self._get_escritorio_or_deny())


class TipoCobrancaViewSet(ModelViewSet):
    queryset = TipoCobranca.objects.all().order_by("nome")
    serializer_class = TipoCobrancaSerializer
    filterset_class = TipoCobrancaFilter
    permission_classes = [IsSuperUserOrReadOnly]


class BancoViewSet(ModelViewSet):
    queryset = Banco.objects.all().order_by("nome")
    serializer_class = BancoSerializer
    filterset_class = BancoFilter
    permission_classes = [IsSuperUserOrReadOnly]


class EscritorioViewSet(ModelViewSet):
    queryset = Escritorio.objects.all().order_by("nome")
    serializer_class = EscritorioSerializer
    filterset_class = EscritorioFilter
    permission_classes = [IsSuperUser]


class PosicaoChequeViewSet(EscritorioScopedMixin, ModelViewSet):
    serializer_class = PosicaoChequeSerializer
    filterset_class = PosicaoChequeFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PosicaoCheque.objects.none()
        user = self.request.user
        return PosicaoCheque.objects.filter(escritorio_id=user.escritorio_id).order_by("nome")


class EntidadeViewSet(EscritorioScopedMixin, ModelViewSet):
    serializer_class = EntidadeSerializer
    filterset_class = EntidadeFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Entidade.objects.none()
        user = self.request.user
        # Ordenado no servidor: a paginação (100 por página) já vem em ordem de nome
        queryset = Entidade.objects.filter(escritorio_id=user.escritorio_id).order_by("nome", "id")

        return queryset


class EscolaViewSet(ModelViewSet):
    serializer_class = EscolaSerializer
    filterset_class = EscolaFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Escola.objects.none()
        user = self.request.user
        queryset = Escola.objects.select_related(
            "entidade", "entidade__escritorio"
        ).filter(entidade__escritorio_id=user.escritorio_id).order_by("nome", "id")

        return queryset

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return EscolaListSerializer

        return EscolaSerializer

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)

        instance = self.get_queryset().get(pk=response.data["id"])
        serializer = EscolaListSerializer(instance, context={"request": request})

        return Response(serializer.data, status=response.status_code)

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)

        instance = self.get_queryset().get(pk=response.data["id"])
        serializer = EscolaListSerializer(instance, context={"request": request})

        return Response(serializer.data, status=response.status_code)


class ResponsavelViewSet(ModelViewSet):
    serializer_class = ResponsavelSerializer
    filterset_class = ResponsavelFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Responsavel.objects.none()
        user = self.request.user
        queryset = Responsavel.objects.select_related(
            "entidade", "entidade__escritorio"
        ).filter(entidade__escritorio_id=user.escritorio_id).order_by("nome", "id")

        return queryset

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return ResponsavelListSerializer

        return ResponsavelSerializer

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)

        instance = self.get_queryset().get(pk=response.data["id"])
        serializer = ResponsavelListSerializer(instance, context={"request": request})

        return Response(serializer.data, status=response.status_code)

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)

        instance = self.get_queryset().get(pk=response.data["id"])
        serializer = ResponsavelListSerializer(instance, context={"request": request})

        return Response(serializer.data, status=response.status_code)


class PosicaoContratoViewSet(EscritorioScopedMixin, ModelViewSet):
    serializer_class = PosicaoContratoSerializer
    filterset_class = PosicaoContratoFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PosicaoContrato.objects.none()
        user = self.request.user
        queryset = PosicaoContrato.objects.filter(escritorio_id=user.escritorio_id).order_by("nome")

        return queryset


class LugarViewSet(EscritorioScopedMixin, ModelViewSet):
    serializer_class = LugarSerializer
    filterset_class = LugarFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Lugar.objects.none()
        user = self.request.user
        queryset = Lugar.objects.filter(escritorio_id=user.escritorio_id).order_by("nome")

        return queryset


class AndamentoViewSet(EscritorioScopedMixin, ModelViewSet):
    serializer_class = AndamentoSerializer
    filterset_class = AndamentoFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Andamento.objects.none()
        user = self.request.user
        queryset = Andamento.objects.filter(escritorio_id=user.escritorio_id).order_by("nome")

        return queryset


class AlineaViewSet(ModelViewSet):
    queryset = Alinea.objects.all().order_by("id")
    serializer_class = AlineaSerializer
    filterset_class = AlineaFilter
    permission_classes = [IsSuperUserOrReadOnly]


class IndiceViewSet(ModelViewSet):
    queryset = Indice.objects.all().order_by("-ano", "-mes")
    serializer_class = IndiceSerializer
    filterset_class = IndiceFilter
    permission_classes = [IsSuperUserOrReadOnly]


class TemplateCartaViewSet(EscritorioScopedMixin, ModelViewSet):
    serializer_class = TemplateCartaSerializer
    filterset_class = TemplateCartaFilter

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return TemplateCarta.objects.none()
        return TemplateCarta.objects.filter(
            escritorio_id=self.request.user.escritorio_id
        ).order_by("nome", "id")
