from django.conf import settings
from django.core.mail import send_mail
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from cobranca.permissions import IsSuperUser
from cobranca.services import enviar_email


class EnviarEmail(APIView):
    permission_classes = [IsSuperUser]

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

    permission_classes = [IsSuperUser]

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
