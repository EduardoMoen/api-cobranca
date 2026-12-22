import datetime
import csv
import io
import re

from decimal import Decimal

from django.utils import timezone
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.http import HttpResponse
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet
from rest_framework.decorators import action

from cobranca.filters import (
    TipoCobrancaFilter,
    AlineaFilter,
    BancoFilter,
    EscritorioFilter,
    PosicaoChequeFilter,
    LugarFilter,
    PosicaoContratoFilter,
    AndamentoFilter,
    EntidadeFilter, ResponsavelFilter, EscolaFilter, DividaFilter, AcordoFilter,
)
from cobranca.acordos import excluir_acordo, salvar_acordo
from cobranca.models import (
    TipoCobranca,
    Banco,
    Escritorio,
    PosicaoCheque,
    Entidade,
    Escola,
    Responsavel,
    PosicaoContrato,
    Alinea,
    BoletoApi,
    Lugar,
    Andamento,
    Acordo,
    AcordoParcela, Divida, ResponsavelImportacao, Indice, BoletoImportacao, ResponsavelApi,
    TelefoneImportacao,
)
from .pdf.carta import gerar_carta_pdf
from .pdf.carta_por_entidade import carta_por_entidade
from .pdf.carta_word import gerar_carta_word
from .pdf.cartas_entidade_word import gerar_carta_entidade_word
from .pdf.extrato import gerar_extrato_pdf
from cobranca.serializers import (
    TipoCobrancaSerializer,
    BancoSerializer,
    EscritorioSerializer,
    PosicaoChequeSerializer,
    EntidadeSerializer,
    EscolaSerializer,
    ResponsavelSerializer,
    PosicaoContratoSerializer,
    LugarSerializer,
    AndamentoSerializer,
    AlineaSerializer,
    AcordoSerializer,
    AcordoParcelaSerializer,
    BoletoSerializer, DividaSerializer, ResponsavelListSerializer, EscolaListSerializer, DividaListSerializer,
    ResponsavelImportacaoSerializer, IndiceSerializer, ResponsavelApiSerializer, AcordoCreateSerializer,
    AcordoDetalheSerializer,
)
from cobranca.services import get_external_data, importar_responsaveis_com_boletos, get_responsaveis_api, enviar_email, \
    distribuir_parcela, ExternalApiError


class TipoCobrancaViewSet(ModelViewSet):
    queryset = TipoCobranca.objects.all().order_by("nome")
    serializer_class = TipoCobrancaSerializer
    filterset_class = TipoCobrancaFilter


class BancoViewSet(ModelViewSet):
    queryset = Banco.objects.all().order_by("nome")
    serializer_class = BancoSerializer
    filterset_class = BancoFilter


class EscritorioViewSet(ModelViewSet):
    queryset = Escritorio.objects.all().order_by("nome")
    serializer_class = EscritorioSerializer
    filterset_class = EscritorioFilter


class PosicaoChequeViewSet(ModelViewSet):
    serializer_class = PosicaoChequeSerializer
    filterset_class = PosicaoChequeFilter

    def get_queryset(self):
        queryset = PosicaoCheque.objects.all().order_by("nome")

        if self.request.method == 'GET':
            user = self.request.user
            queryset = queryset.filter(escritorio_id=user.escritorio_id)

        return queryset


class EntidadeViewSet(ModelViewSet):
    serializer_class = EntidadeSerializer
    filterset_class = EntidadeFilter

    def get_queryset(self):
        user = self.request.user
        # Ordenado no servidor: a paginação (100 por página) já vem em ordem de nome
        queryset = Entidade.objects.filter(escritorio_id=user.escritorio_id).order_by("nome", "id")

        return queryset


class EscolaViewSet(ModelViewSet):
    serializer_class = EscolaSerializer
    filterset_class = EscolaFilter

    def get_queryset(self):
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


class PosicaoContratoViewSet(ModelViewSet):
    serializer_class = PosicaoContratoSerializer
    filterset_class = PosicaoContratoFilter

    def get_queryset(self):
        user = self.request.user
        queryset = PosicaoContrato.objects.filter(escritorio_id=user.escritorio_id).order_by("nome")

        return queryset


class LugarViewSet(ModelViewSet):
    serializer_class = LugarSerializer
    filterset_class = LugarFilter

    def get_queryset(self):
        user = self.request.user
        queryset = Lugar.objects.filter(escritorio_id=user.escritorio_id).order_by("nome")

        return queryset


class AndamentoViewSet(ModelViewSet):
    serializer_class = AndamentoSerializer
    filterset_class = AndamentoFilter

    def get_queryset(self):
        user = self.request.user
        queryset = Andamento.objects.filter(escritorio_id=user.escritorio_id).order_by("nome")

        return queryset


class AlineaViewSet(ModelViewSet):
    queryset = Alinea.objects.all().order_by("id")
    serializer_class = AlineaSerializer
    filterset_class = AlineaFilter


class AcordoViewSet(ModelViewSet):
    serializer_class = AcordoSerializer
    filterset_class = AcordoFilter

    def get_queryset(self):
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
    queryset = AcordoParcela.objects.all()
    serializer_class = AcordoParcelaSerializer


class IndiceViewSet(ModelViewSet):
    queryset = Indice.objects.all()
    serializer_class = IndiceSerializer


class DividaViewSet(ModelViewSet):
    serializer_class = DividaSerializer
    filterset_class = DividaFilter

    def get_queryset(self):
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
        ).filter(entidade__escritorio_id=user.escritorio_id)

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
        url_path=r"calculado/(?P<honorarios>\d+)"
    )
    def calculado(self, request, pk=None, honorarios=None):
        valor_multa = Decimal(2)
        valor_juros = Decimal(1)
        valor_honorarios = Decimal(honorarios)

        dividas = Divida.objects.filter(responsavel_id=pk)

        indices = list(
            Indice.objects.all().order_by("ano", "mes")
        )

        for divida in dividas:
            divida.dataInicioJuro = divida.dataVencimento
            divida.dataAcertoJw = datetime.date.today()

            divida.numeroDias = (
                divida.dataAcertoJw - divida.dataInicioJuro
            ).days

            divida.mesInicioCorrecao = divida.dataInicioJuro.month
            divida.anoInicioCorrecao = divida.dataInicioJuro.year
            divida.indiceInicial = self._buscar_indice(
                indices,
                divida.anoInicioCorrecao,
                divida.mesInicioCorrecao,
            )

            divida.mesFimCorrecao = divida.dataAcertoJw.month
            divida.anoFimCorrecao = divida.dataAcertoJw.year
            divida.indiceFinal = self._buscar_indice(
                indices,
                divida.anoFimCorrecao,
                divida.mesFimCorrecao,
            )

            divida.valorCorrigido = divida.valorCobranca / divida.indiceInicial * divida.indiceFinal

            divida.percentualMulta = valor_multa
            divida.valorMultaJw = divida.percentualMulta * divida.valorCobranca / 100

            divida.percentualJuros = valor_juros
            divida.valorJuroJw = divida.valorCorrigido * divida.numeroDias * divida.percentualJuros / 100 / 30

            divida.valorSubtotal = divida.valorCorrigido + divida.valorMultaJw + divida.valorJuroJw

            divida.percentualHonorarios = valor_honorarios
            divida.valorHonorarios = divida.valorSubtotal * divida.percentualHonorarios / 100

            divida.valorTotal = divida.valorSubtotal + divida.valorHonorarios

            divida.save()

        serializer = DividaListSerializer(dividas, many=True)

        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def zerado(self, request, pk=None):

        dividas = Divida.objects.filter(responsavel_id=pk)

        dividas.update(percentualJuros=Decimal("0"))

        serializer = DividaListSerializer(dividas, many=True)

        return Response(serializer.data)


IMPORT_BATCH_SIZE = 1000
MAX_ERROS_RETORNADOS = 20


def _importar_da_api(buscar, serializer_class, model):
    """
    Busca todas as páginas da API externa, valida e substitui o conteúdo da tabela.

    Tudo ou nada: a tabela é esvaziada e recarregada na mesma transação.
    Se uma página falhar ou algum registro for inválido, os dados atuais são mantidos.
    """
    try:
        data = buscar()
    except ExternalApiError as e:
        return Response({"error": str(e)}, status=status.HTTP_502_BAD_GATEWAY)

    if not data or "result" not in data:
        return Response({"error": "Não foi possível obter dados da API"}, status=status.HTTP_400_BAD_REQUEST)

    items = data["result"]
    if not items:
        # Proteção: não apaga a tabela se a API responder vazio (ex.: instabilidade)
        return Response(
            {"error": "A API não retornou registros; os dados atuais foram mantidos."},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    serializer = serializer_class(data=items, many=True)
    if not serializer.is_valid():
        erros = [
            {"registro": indice, "erros": erro}
            for indice, erro in enumerate(serializer.errors, start=1)
            if erro
        ]
        return Response(
            {
                "error": f"{len(erros)} registro(s) inválido(s); nada foi importado.",
                "erros": erros[:MAX_ERROS_RETORNADOS],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        apagados, _ = model.objects.all().delete()
        criados = model.objects.bulk_create(
            [model(**valores) for valores in serializer.validated_data],
            batch_size=IMPORT_BATCH_SIZE,
        )

    resposta = {
        "paginas": data.get("totalPages"),
        "total_registros_api": data.get("totalRecords"),
        "total_recebidos": len(items),
        "registros_apagados": apagados,
        "total_importados": len(criados),
    }
    nao_obtidos = data.get("nao_obtidos") or []
    if nao_obtidos:
        # Registros que a API externa não devolveu nem buscando um a um
        resposta["total_nao_obtidos"] = len(nao_obtidos)
        resposta["nao_obtidos"] = nao_obtidos[:MAX_ERROS_RETORNADOS]
        resposta["paginas_com_falha"] = data.get("paginas_com_falha")
    return Response(resposta, status=status.HTTP_201_CREATED)


class ImportBoletosView(APIView):
    """Importa todos os boletos da API externa para BoletoApi (todas as páginas)."""

    def post(self, request):
        return _importar_da_api(get_external_data, BoletoSerializer, BoletoApi)


class ImportResponsaveisApi(APIView):
    """Importa todos os responsáveis da API externa para ResponsavelApi (todas as páginas)."""

    def post(self, request):
        return _importar_da_api(get_responsaveis_api, ResponsavelApiSerializer, ResponsavelApi)


def _codigos_escola(codigo_escola: str):
    """'ENTIDADE|ESCOLA' → (entidade, escola); sem '|' a escola é '1' (mesma regra do serializer)."""
    try:
        cod_entidade, cod_escola = codigo_escola.split("|")
    except ValueError:
        cod_entidade, cod_escola = codigo_escola, "1"
    return str(cod_entidade), str(cod_escola)


def _importar_responsaveis_com_boletos(status_cobranca: int):
    """
    Busca TODAS as páginas de responsaveis-com-boletos?StatusCobranca=<status>
    (mesma paginação do importar-boletosApi) e grava no staging
    (ResponsavelImportacao + BoletoImportacao + TelefoneImportacao).

    Não apaga o staging antes (use "Limpar Importação"): assim os status 1 e 2 se somam.
    Tudo ou nada: registro inválido ou entidade/escola não cadastrada → nada é gravado.
    """
    try:
        data = importar_responsaveis_com_boletos(status_cobranca)
    except ExternalApiError as e:
        return Response({"error": str(e)}, status=status.HTTP_502_BAD_GATEWAY)

    items = data["result"]

    serializer = ResponsavelImportacaoSerializer(data=items, many=True)
    if not serializer.is_valid():
        erros = [
            {"registro": indice, "cpf": (items[indice - 1] or {}).get("cpf"), "erros": erro}
            for indice, erro in enumerate(serializer.errors, start=1)
            if erro
        ]
        return Response(
            {
                "error": f"{len(erros)} registro(s) inválido(s); nada foi importado.",
                "erros": erros[:MAX_ERROS_RETORNADOS],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Entidades e escolas em 2 consultas (o serializer.save() fazia ~3 INSERTs por responsável)
    chaves = {_codigos_escola(r["codigo_escola"]) for r in serializer.validated_data}
    entidades = {str(e.codigo): e for e in Entidade.objects.filter(codigo__in={c[0] for c in chaves})}
    escolas = {
        (str(e.entidade.codigo), str(e.codigo)): e
        for e in Escola.objects.select_related("entidade").filter(entidade__in=entidades.values())
    }
    faltando = sorted(f"{ent}|{esc}" for ent, esc in chaves if (ent, esc) not in escolas)
    if faltando:
        return Response(
            {
                "error": f"{len(faltando)} entidade/escola não cadastrada(s); nada foi importado.",
                "nao_cadastradas": faltando[:MAX_ERROS_RETORNADOS],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    responsaveis, boletos, telefones = [], [], []
    for valores in serializer.validated_data:
        valores = dict(valores)
        boletos_data = valores.pop("boletos", [])
        telefones_data = valores.pop("telefones", [])
        responsavel = ResponsavelImportacao(**valores)  # o UUID é gerado aqui, antes do INSERT
        escola = escolas[_codigos_escola(responsavel.codigo_escola)]
        responsaveis.append(responsavel)
        boletos.extend(BoletoImportacao(responsavel=responsavel, escola=escola, **b) for b in boletos_data)
        telefones.extend(TelefoneImportacao(responsavel=responsavel, **t) for t in telefones_data)

    with transaction.atomic():
        ResponsavelImportacao.objects.bulk_create(responsaveis, batch_size=IMPORT_BATCH_SIZE)
        BoletoImportacao.objects.bulk_create(boletos, batch_size=IMPORT_BATCH_SIZE)
        TelefoneImportacao.objects.bulk_create(telefones, batch_size=IMPORT_BATCH_SIZE)

    resposta = {
        "status_cobranca": status_cobranca,
        "paginas": data.get("totalPages"),
        "total_registros_api": data.get("totalRecords"),
        "total_recebidos": len(items),
        "total_importados": len(responsaveis),
        "boletos_importados": len(boletos),
        "telefones_importados": len(telefones),
    }
    nao_obtidos = data.get("nao_obtidos") or []
    if nao_obtidos:
        resposta["total_nao_obtidos"] = len(nao_obtidos)
        resposta["nao_obtidos"] = nao_obtidos[:MAX_ERROS_RETORNADOS]
        resposta["paginas_com_falha"] = data.get("paginas_com_falha")
    return Response(resposta, status=status.HTTP_200_OK)


class ImportarResponsaveisComBoletos(APIView):
    """StatusCobranca=1, todas as páginas."""

    def post(self, request):
        return _importar_responsaveis_com_boletos(1)


class ImportarResponsaveisComBoletos2(APIView):
    """StatusCobranca=2, todas as páginas."""

    def post(self, request):
        return _importar_responsaveis_com_boletos(2)

def extrato_view(request, responsavel_id):
    #Busca responsavel
    responsavel = get_object_or_404(Responsavel, id=responsavel_id)

    dividas = responsavel.dividas.all().order_by("dataVencimento")

    pdf_buffer = gerar_extrato_pdf(responsavel, dividas)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'inline; filename="extrato_{responsavel.nome}.pdf"'
    )

    return response


def carta_view(request, responsavel_id):
    responsavel = get_object_or_404(Responsavel, id=responsavel_id)
    dividas = responsavel.dividas.all().order_by("nomeAluno")

    pdf_buffer = gerar_carta_pdf(responsavel, dividas)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="carta.pdf"'

    return response

def carta_word_view(request, responsavel_id):
    responsavel = get_object_or_404(Responsavel, id=responsavel_id)
    dividas = responsavel.dividas.all().order_by("nomeAluno")

    word_buffer = gerar_carta_word(responsavel, dividas)

    response = HttpResponse(
        word_buffer,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    response["Content-Disposition"] = (
        'attachment; filename="carta.docx"'
    )

    return response


def carta_por_entidade_view(request, entidade_id):
    entidade = get_object_or_404(Entidade, id=entidade_id)
    dividas = entidade.dividas.all().order_by("responsavel")

    pdf_buffer = carta_por_entidade(dividas)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="Carta_entidade.pdf"'

    return response

def carta_por_entidade_word_view(request, entidade_id):
    entidade = get_object_or_404(Entidade, id=entidade_id)
    dividas = entidade.dividas.all().order_by("responsavel")

    word_buffer = gerar_carta_entidade_word(dividas)

    response = HttpResponse(
        word_buffer,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    response["Content-Disposition"] = (
        'attachment; filename="carta.docx"'
    )

    return response

def carta_por_escola_word_view(request, escola_id):
    escola = get_object_or_404(Escola, id=escola_id)
    dividas = escola.dividas.all().order_by("responsavel")

    word_buffer = gerar_carta_entidade_word(dividas)

    response = HttpResponse(
        word_buffer,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    response["Content-Disposition"] = (
        'attachment; filename="carta.docx"'
    )

    return response

def carta_por_escola_view(request, escola_id):
    escola = get_object_or_404(Escola, id=escola_id)
    dividas = escola.dividas.all().order_by("responsavel")

    pdf_buffer = carta_por_entidade(dividas)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="Carta_escola.pdf"'

    return response

class EnviarEmail(APIView):
    def post(self, request):

        enviar_email()

        return Response({"message": "Email enviado!"})


# Tela "Envios" → botão "Enviar Cobranças Por E-Mail" (por enquanto, e-mail de teste fixo)
ENVIO_TESTE_DESTINATARIO = "eltonucb@hotmail.com"
ENVIO_TESTE_ASSUNTO = "Teste de envio 2026 sistema novo"
ENVIO_TESTE_TEXTO = "Mariazinha tinha um carneirinho"


class EnviarCobrancasEmail(APIView):
    """
    Envia o e-mail pela conta SMTP configurada em settings (EMAIL_HOST_USER).
    A senha vem da variável de ambiente EMAIL_PASSWORD (Railway / .env local).
    """

    def post(self, request):
        if not settings.EMAIL_HOST_PASSWORD:
            return Response(
                {"error": "Senha do e-mail não configurada (variável EMAIL_PASSWORD)."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        try:
            enviados = send_mail(
                subject=ENVIO_TESTE_ASSUNTO,
                message=ENVIO_TESTE_TEXTO,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[ENVIO_TESTE_DESTINATARIO],
                fail_silently=False,
            )
        except Exception as e:
            # Falha de SMTP (login, conexão, recusa): mostra o motivo na tela
            return Response(
                {"error": f"Falha ao enviar o e-mail: {e.__class__.__name__}: {e}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(
            {
                "enviados": enviados,
                "destinatario": ENVIO_TESTE_DESTINATARIO,
                "assunto": ENVIO_TESTE_ASSUNTO,
            }
        )


class LimparImportacao(APIView):
    """
    Apaga as tabelas de staging da importação:
    cobranca_boletoimportacao, cobranca_telefoneimportacao e cobranca_responsavelimportacao.
    Os telefones também saem porque apontam para o responsável com PROTECT.
    Não mexe em Responsavel nem em Divida.
    """

    @transaction.atomic
    def post(self, request):
        boletos, _ = BoletoImportacao.objects.all().delete()
        telefones, _ = TelefoneImportacao.objects.all().delete()
        responsaveis, _ = ResponsavelImportacao.objects.all().delete()
        return Response(
            {
                "boletos_apagados": boletos,
                "telefones_apagados": telefones,
                "responsaveis_apagados": responsaveis,
            }
        )


class ValidarResponsaveis(APIView):
    def post(self, request):

        importados = ResponsavelImportacao.objects.all()

        criados = 0
        atualizados = 0
        erros = 0

        entidades = {
            entidade.codigo: entidade
            for entidade in Entidade.objects.all()
        }

        for item in importados.iterator():

            if not item.cpf:
                continue

            try:
                codigo = item.codigo_escola[:6]
                entidade = entidades.get(codigo)

                # entidade = Entidade.objects.get(codigo=item.codigo_escola[:6])

                obj, created = Responsavel.objects.update_or_create(
                    cpf=item.cpf,
                    entidade=entidade,
                    defaults={
                        "nome": item.nome,
                        "endereco": item.endereco,
                        "bairro": item.bairro,
                        "cidade": item.cidade,
                        "uf": item.uf,
                        "cep": item.cep,
                        "rg": item.rg,
                        "email": item.email,
                    }
                )

                if created:
                    criados += 1
                else:
                    atualizados += 1

            except Exception as e:
                erros += 1
                print(f"Erro no CPF {item.cpf}: {e}")

        return Response({
            "criados": criados,
            "atualizados": atualizados,
            "erros": erros,
        })


# class ValidarBoletos(APIView):
#     def post(self, request):
#
#         importados = BoletoImportacao.objects.all()
#
#         criados = 0
#         atualizados = 0
#         erros = 0
#
#         tipoCobranca = TipoCobranca.objects.get(id=1)
#
#         entidades = {e.codigo: e for e in Entidade.objects.all()}
#         responsaveis = {r.cpf: r for r in Responsavel.objects.all()}
#
#         for item in importados:
#
#             if not item.numero_carne:
#                 continue
#
#             try:
#                 entidade_codigo = item.responsavel.codigo_escola[:6]
#
#                 entidade = entidades.get(entidade_codigo)
#                 if not entidade:
#                     raise Exception(f"Entidade não encontrada: {entidade}")
#
#                 responsavel = responsaveis.get(item.responsavel.cpf)
#
#                 obj, created = Divida.objects.update_or_create(
#                     codigoCobranca=item.codigo_carne,
#                     defaults={
#                         "numeroCobranca": item.numero_carne,
#                         "responsavel": responsavel,
#                         "tipoCobranca": tipoCobranca,
#                         "dataVencimento": item.data_vencimento,
#                         "valorCobranca": item.valor,
#                         "valorMulta": item.multa,
#                         "codigoAluno": item.codigo_aluno,
#                         "percentualMulta": item.percentual_multa,
#                         "percentualJuros": item.percentual_juro,
#                         "serie": item.serie_turma,
#                         "nomeAluno": item.aluno_nome,
#                         "entidade": entidade,
#                         "escola": item.escola,
#                     }
#                 )
#
#                 if created:
#                     criados += 1
#                 else:
#                     atualizados += 1
#
#             except Exception as e:
#                 erros += 1
#                 print(f"Erro no Codigo {item.codigo_carne}: {e}")
#
#         return Response({
#             "criados": criados,
#             "atualizados": atualizados,
#             "erros": erros
#         })


class ValidarBoletos(APIView):

    def post(self, request):

        importados = (
            BoletoImportacao.objects
            .select_related("responsavel")
            .all()
        )

        criados = 0
        atualizados = 0
        erros = 0

        tipo_cobranca = TipoCobranca.objects.get(id=1)

        entidades = {
            e.codigo: e
            for e in Entidade.objects.all()
        }

        responsaveis = {
            r.cpf: r
            for r in Responsavel.objects.all()
        }

        # carrega tudo uma vez
        dividas = {
            d.codigoCobranca: d
            for d in Divida.objects.all()
        }

        for item in importados:

            if not item.numero_carne:
                continue

            try:

                entidade_codigo = (
                    item.responsavel.codigo_escola[:6]
                )

                entidade = entidades.get(entidade_codigo)

                if not entidade:
                    raise Exception(
                        f"Entidade não encontrada: {entidade_codigo}"
                    )

                responsavel = responsaveis.get(
                    item.responsavel.cpf
                )

                divida = dividas.get(item.codigo_carne)

                if divida:

                    divida.dataUltimaImportacao = datetime.date.today()
                    divida.numeroCobranca = item.numero_carne
                    divida.responsavel = responsavel
                    divida.tipoCobranca = tipo_cobranca
                    divida.dataVencimento = item.data_vencimento
                    divida.valorCobranca = item.valor
                    divida.valorMulta = item.multa
                    divida.codigoAluno = item.codigo_aluno
                    divida.percentualMulta = item.percentual_multa
                    divida.percentualJuros = item.percentual_juro
                    divida.serie = item.serie_turma
                    divida.nomeAluno = item.aluno_nome
                    divida.entidade = entidade
                    divida.escola_id = item.escola_id

                    divida.save()

                    atualizados += 1

                else:

                    nova = Divida.objects.create(
                        dataPrimeiraImportacao=datetime.date.today(),
                        dataUltimaImportacao=datetime.date.today(),
                        codigoCobranca=item.codigo_carne,
                        numeroCobranca=item.numero_carne,
                        responsavel=responsavel,
                        tipoCobranca=tipo_cobranca,
                        dataVencimento=item.data_vencimento,
                        valorCobranca=item.valor,
                        valorMulta=item.multa,
                        codigoAluno=item.codigo_aluno,
                        percentualMulta=item.percentual_multa,
                        percentualJuros=item.percentual_juro,
                        serie=item.serie_turma,
                        nomeAluno=item.aluno_nome,
                        entidade=entidade,
                        escola=item.escola,
                    )

                    dividas[item.codigo_carne] = nova

                    criados += 1

            except Exception as e:
                erros += 1
                print(
                    f"Erro no Codigo {item.codigo_carne}: {e}"
                )

        return Response({
            "criados": criados,
            "atualizados": atualizados,
            "erros": erros
        })


CPF_REGEX = re.compile(r"\D")

IDX_ESCOLA = 1
IDX_CPF = 2
IDX_NOME = 3
IDX_RG = 4
IDX_ENDERECO = 5
IDX_NUMERO_CASA = 6
IDX_BAIRRO = 8
IDX_CIDADE = 9
IDX_UF = 10
IDX_CEP = 11
IDX_TELEFONES = 12
IDX_NUMERO_COBRANCA = 15
IDX_DATA_VENCIMENTO = 16
IDX_VALOR_ACAO = 17
IDX_VALOR = 18
IDX_CODIGO_ALUNO = 19
IDX_NOME_ALUNO = 20
IDX_SERIE = 21


def limpar_cpf(value):
    return CPF_REGEX.sub("", value or "")

def formatar_data(data_str):
    if not data_str:
        return None

    return datetime.datetime.strptime(
        data_str,
        "%d/%m/%Y"
    ).date()

def formatar_valor(valor):
    if not valor:
        return None

    valor = valor.replace(".", "").replace(",", ".")
    return Decimal(valor)


def formata_serie(turma_string):
    if not turma_string:
        return ""

    turma_string = turma_string.lower()

    return (
        turma_string
        .replace("turma:", "")
        .strip()[:20]
    )


class ImportCsvView(APIView):
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):

        file = request.FILES.get("file")

        if not file:
            return Response(
                {"error": "Arquivo não enviado"},
                status=400,
            )

        decoded = io.TextIOWrapper(
            file.file,
            encoding="utf-8"
        )

        reader = csv.reader(decoded, delimiter=";")

        next(reader, None)

        erros = []

        responsaveis_sucesso = 0
        dividas_sucesso = 0

        novos_responsaveis = {}
        novas_dividas = []

        entidade = Entidade.objects.get(codigo="123456") # Codigo do Grupo Objetivo

        escolas_cache = {
            e.codigo: e
            for e in Escola.objects.filter(entidade=entidade)
        }

        rows = list(reader)

        cpfs = {
            limpar_cpf(row[IDX_CPF])
            for row in rows
            if row[IDX_CPF]
        }

        with transaction.atomic():

            for i, row in enumerate(rows, start=1):

                try:

                    cpf = limpar_cpf(row[IDX_CPF])

                    if not cpf:
                        raise ValueError("CPF vazio")

                    obj = Responsavel(
                        nome=row[IDX_NOME].strip(),
                        cpf=limpar_cpf(row[IDX_CPF]).strip(),
                        rg=row[IDX_RG].strip(),
                        endereco=row[IDX_ENDERECO].strip(),
                        complemento=row[IDX_NUMERO_CASA].strip(),
                        bairro=row[IDX_BAIRRO].strip(),
                        cidade=row[IDX_CIDADE].strip(),
                        uf=row[IDX_UF].strip(),
                        cep=row[IDX_CEP].strip(),
                        telefones=row[IDX_TELEFONES].strip(),
                        entidade=entidade,
                    )

                    key = (entidade.id, cpf)

                    novos_responsaveis[key] = obj

                    responsaveis_sucesso += 1

                except Exception as e:

                    erros.append({
                        "linha": i,
                        "erro": str(e),
                    })

            Responsavel.objects.bulk_create(
                novos_responsaveis.values(),
                update_conflicts=True,
                unique_fields=["entidade", "cpf"],
                update_fields=[
                    "nome",
                    "rg",
                    "endereco",
                    "complemento",
                    "bairro",
                    "cidade",
                    "uf",
                    "cep",
                    "telefones",
                ],
                batch_size=1000
            )

            responsaveis_cache = {
                r.cpf: r
                for r in Responsavel.objects.filter(
                    entidade=entidade,
                    cpf__in=cpfs
                )
            }



            for i, row in enumerate(rows, start=1):

                try:

                    cpf = limpar_cpf(row[IDX_CPF])

                    responsavel = responsaveis_cache.get(cpf)

                    if not responsavel:
                        raise ValueError(
                            f"Responsável não encontrado: {cpf}"
                        )

                    escola = escolas_cache.get(
                        row[IDX_ESCOLA]
                    )

                    if not escola:
                        raise ValueError(
                            f"Escola não encontrada: {row[IDX_ESCOLA]}"
                        )

                    numero_cobranca = row[IDX_NUMERO_COBRANCA].strip()

                    if not numero_cobranca:
                        raise ValueError(
                            "Número da cobrança vazio"
                        )

                    data_vencimento = formatar_data(
                        row[IDX_DATA_VENCIMENTO]
                    )

                    obj = Divida(
                        entidade=entidade,
                        responsavel=responsavel,
                        responsavelAtual=responsavel,
                        tipoCobranca_id=1,
                        numeroCobranca=numero_cobranca,
                        dataVencimento=data_vencimento,
                        valorCobrancaAcao=formatar_valor(
                            row[IDX_VALOR_ACAO]
                        ),
                        valorCobranca=formatar_valor(
                            row[IDX_VALOR]
                        ),
                        escola=escola,
                        nomeAluno=row[IDX_NOME_ALUNO].strip(),
                        codigoAluno=row[IDX_CODIGO_ALUNO].strip(),
                        serie=formata_serie(
                            row[IDX_SERIE]
                        ).strip(),
                        ano=data_vencimento.year
                    )

                    novas_dividas.append(obj)

                    dividas_sucesso += 1

                except Exception as e:

                    erros.append({
                        "linha": i,
                        "erro": str(e),
                    })

            Divida.objects.bulk_create(
                novas_dividas,
                update_conflicts=True,
                unique_fields=[
                    "numeroCobranca",
                    "entidade",
                ],
                update_fields=[
                    "responsavel",
                    "responsavelAtual",
                    "tipoCobranca",
                    "dataVencimento",
                    "valorCobrancaAcao",
                    "valorCobranca",
                    "escola",
                    "nomeAluno",
                    "codigoAluno",
                    "serie",
                ],
                batch_size=1000
            )

        return Response({
            "responsaveis-importados": responsaveis_sucesso,
            "dividas-importadas": dividas_sucesso,
            "erros": erros
        }, status=status.HTTP_200_OK)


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
                "mensagem": "Acordo criado com sucesso"
            },
            status=201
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

        parcela = get_object_or_404(AcordoParcela, id=parcela_id)

        parcela.data_pagamento = datetime.date.today()
        parcela.save()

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
            data_pagamento=None,
        ).order_by("vencimento").first()

        if not parcela:
            return Response(
                {"detail": "Nenhuma parcela não paga encontrada"},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = AcordoParcelaSerializer(parcela)

        return Response(serializer.data)