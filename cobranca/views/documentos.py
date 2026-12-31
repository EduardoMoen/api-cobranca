from django.db.models import Q
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from cobranca.models import Entidade, Escola, Responsavel, TemplateCarta
from cobranca.pdf.carta import gerar_carta_pdf
from cobranca.pdf.carta_por_entidade import carta_por_entidade
from cobranca.pdf.carta_word import gerar_carta_word
from cobranca.pdf.cartas_entidade_word import gerar_carta_entidade_word
from cobranca.pdf.extrato import gerar_extrato_pdf
from cobranca.pdf.extrato_sem_honorarios import gerar_extrato_sem_honorarios_pdf

_DIVIDAS_SELECT_RELATED = ("responsavel", "escola", "entidade", "entidade__escritorio")

_EXCLUIR_EXTRATO = (
    Q(statusAcordo=True)
    | Q(statusCancelado=True)
    | Q(statusPagoJw=True)
    | Q(statusEstornado=True)
    | Q(valorPago__gt=0)
)
_EXCLUIR_CARTA = _EXCLUIR_EXTRATO | Q(statusNaoEnviarCarta=True)


def _sem_dividas_response():
    return Response(
        {"detail": "Nenhuma dívida encontrada para gerar o documento."},
        status=status.HTTP_404_NOT_FOUND,
    )


def _obter_template_texto(request) -> str | None:
    template_id = (request.query_params.get("template_id") or "").strip()
    if not template_id:
        return None
    template = get_object_or_404(
        TemplateCarta,
        id=template_id,
        escritorio_id=request.user.escritorio_id,
    )
    return template.texto


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def extrato_view(request, responsavel_id):
    # Busca responsavel no escritório do usuário
    responsavel = get_object_or_404(
        Responsavel,
        id=responsavel_id,
        entidade__escritorio_id=request.user.escritorio_id,
    )

    dividas = list(
        responsavel.dividas.exclude(_EXCLUIR_EXTRATO)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("dataVencimento")
    )
    if not dividas:
        return _sem_dividas_response()

    pdf_buffer = gerar_extrato_pdf(responsavel, dividas)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="extrato_{responsavel.nome}.pdf"'
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def extrato_sem_honorarios_view(request, responsavel_id):
    responsavel = get_object_or_404(
        Responsavel,
        id=responsavel_id,
        entidade__escritorio_id=request.user.escritorio_id,
    )

    dividas = list(
        responsavel.dividas.exclude(_EXCLUIR_EXTRATO)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("dataVencimento")
    )
    if not dividas:
        return _sem_dividas_response()

    pdf_buffer = gerar_extrato_sem_honorarios_pdf(responsavel, dividas)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'inline; filename="extrato_sem_honorarios_{responsavel.nome}.pdf"'
    )
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def carta_view(request, responsavel_id):
    responsavel = get_object_or_404(
        Responsavel,
        id=responsavel_id,
        entidade__escritorio_id=request.user.escritorio_id,
    )
    dividas = list(
        responsavel.dividas.exclude(_EXCLUIR_CARTA)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("nomeAluno")
    )
    if not dividas:
        return _sem_dividas_response()

    template_texto = _obter_template_texto(request)
    pdf_buffer = gerar_carta_pdf(responsavel, dividas, template_texto=template_texto)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="carta.pdf"'
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def carta_word_view(request, responsavel_id):
    responsavel = get_object_or_404(
        Responsavel,
        id=responsavel_id,
        entidade__escritorio_id=request.user.escritorio_id,
    )
    dividas = list(
        responsavel.dividas.exclude(_EXCLUIR_CARTA)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("nomeAluno")
    )
    if not dividas:
        return _sem_dividas_response()

    template_texto = _obter_template_texto(request)
    word_buffer = gerar_carta_word(responsavel, dividas, template_texto=template_texto)

    response = HttpResponse(
        word_buffer,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    response["Content-Disposition"] = 'attachment; filename="carta.docx"'
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def carta_por_entidade_view(request, entidade_id):
    entidade = get_object_or_404(
        Entidade,
        id=entidade_id,
        escritorio_id=request.user.escritorio_id,
    )
    dividas = list(
        entidade.dividas.exclude(_EXCLUIR_CARTA)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("responsavel")
    )
    if not dividas:
        return _sem_dividas_response()

    template_texto = _obter_template_texto(request)
    pdf_buffer = carta_por_entidade(dividas, template_texto=template_texto)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="Carta_entidade.pdf"'
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def carta_por_entidade_word_view(request, entidade_id):
    entidade = get_object_or_404(
        Entidade,
        id=entidade_id,
        escritorio_id=request.user.escritorio_id,
    )
    dividas = list(
        entidade.dividas.exclude(_EXCLUIR_CARTA)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("responsavel")
    )
    if not dividas:
        return _sem_dividas_response()

    template_texto = _obter_template_texto(request)
    word_buffer = gerar_carta_entidade_word(dividas, template_texto=template_texto)

    response = HttpResponse(
        word_buffer,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    response["Content-Disposition"] = 'attachment; filename="carta.docx"'
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def carta_por_escola_word_view(request, escola_id):
    escola = get_object_or_404(
        Escola,
        id=escola_id,
        entidade__escritorio_id=request.user.escritorio_id,
    )
    dividas = list(
        escola.dividas.exclude(_EXCLUIR_CARTA)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("responsavel")
    )
    if not dividas:
        return _sem_dividas_response()

    template_texto = _obter_template_texto(request)
    word_buffer = gerar_carta_entidade_word(dividas, template_texto=template_texto)

    response = HttpResponse(
        word_buffer,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    response["Content-Disposition"] = 'attachment; filename="carta.docx"'
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def carta_por_escola_view(request, escola_id):
    escola = get_object_or_404(
        Escola,
        id=escola_id,
        entidade__escritorio_id=request.user.escritorio_id,
    )
    dividas = list(
        escola.dividas.exclude(_EXCLUIR_CARTA)
        .select_related(*_DIVIDAS_SELECT_RELATED)
        .order_by("responsavel")
    )
    if not dividas:
        return _sem_dividas_response()

    template_texto = _obter_template_texto(request)
    pdf_buffer = carta_por_entidade(dividas, template_texto=template_texto)

    response = HttpResponse(pdf_buffer, content_type="application/pdf")
    response["Content-Disposition"] = 'inline; filename="Carta_escola.pdf"'
    return response
