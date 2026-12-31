from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from cobranca.importacao import (
    importar_csv_arquivo,
    importar_da_api,
    importar_responsaveis_com_boletos_staging,
    limpar_importacao_staging,
    validar_boletos_staging,
    validar_responsaveis_staging,
)
from cobranca.models import BoletoApi, ResponsavelApi
from cobranca.permissions import IsSuperUser
from cobranca.serializers import BoletoSerializer, ResponsavelApiSerializer
from cobranca.services import get_external_data, get_responsaveis_api


class ImportBoletosView(APIView):
    """Importa todos os boletos da API externa para BoletoApi (todas as páginas)."""

    permission_classes = [IsSuperUser]

    def post(self, request):
        return importar_da_api(get_external_data, BoletoSerializer, BoletoApi)


class ImportResponsaveisApi(APIView):
    """Importa todos os responsáveis da API externa para ResponsavelApi (todas as páginas)."""

    permission_classes = [IsSuperUser]

    def post(self, request):
        return importar_da_api(get_responsaveis_api, ResponsavelApiSerializer, ResponsavelApi)


class ImportarResponsaveisComBoletos(APIView):
    """StatusCobranca=1, todas as páginas."""

    permission_classes = [IsSuperUser]

    def post(self, request):
        return importar_responsaveis_com_boletos_staging(1)


class ImportarResponsaveisComBoletos2(APIView):
    """StatusCobranca=2, todas as páginas."""

    permission_classes = [IsSuperUser]

    def post(self, request):
        return importar_responsaveis_com_boletos_staging(2)


class LimparImportacao(APIView):
    """
    Apaga as tabelas de staging da importação:
    cobranca_boletoimportacao, cobranca_telefoneimportacao e cobranca_responsavelimportacao.
    Os telefones também saem porque apontam para o responsável com PROTECT.
    Não mexe em Responsavel nem em Divida.
    """

    permission_classes = [IsSuperUser]

    def post(self, request):
        return Response(limpar_importacao_staging())


class ValidarResponsaveis(APIView):
    permission_classes = [IsSuperUser]

    def post(self, request):
        return Response(validar_responsaveis_staging())


class ValidarBoletos(APIView):
    permission_classes = [IsSuperUser]

    def post(self, request):
        return Response(validar_boletos_staging())


class ImportCsvView(APIView):
    parser_classes = [MultiPartParser, FormParser]
    permission_classes = [IsSuperUser]

    def post(self, request):
        file = request.FILES.get("file")

        if not file:
            return Response(
                {"error": "Arquivo não enviado"},
                status=400,
            )

        return Response(importar_csv_arquivo(file), status=status.HTTP_200_OK)
