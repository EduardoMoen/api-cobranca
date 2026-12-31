from django.db import IntegrityError
from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    """Converte erros comuns de banco em respostas HTTP adequadas."""
    response = exception_handler(exc, context)
    if response is not None:
        return response

    if isinstance(exc, ProtectedError):
        return Response(
            {"detail": "Não é possível excluir: o registro possui vínculos com outros dados."},
            status=status.HTTP_409_CONFLICT,
        )

    if isinstance(exc, IntegrityError):
        return Response(
            {"detail": "Registro duplicado ou violação de integridade no banco de dados."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return None
