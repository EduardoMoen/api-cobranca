import requests
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from decimal import Decimal
from django.db.models import Sum

from django.db import transaction, IntegrityError
from rest_framework.response import Response

from cobranca.models import Divida, Baixa, AcordoParcela
from cobranca.serializers import ResponsavelImportacaoSerializer


class ExternalApiError(Exception):
    """Falha ao obter uma página da API externa (a importação inteira é abortada)."""


# Requisições simultâneas à API externa ao buscar as páginas restantes
EXTERNAL_MAX_WORKERS = int(os.getenv("EXTERNAL_API_MAX_WORKERS", "8"))
EXTERNAL_TIMEOUT = int(os.getenv("EXTERNAL_API_TIMEOUT", "120"))
EXTERNAL_RETRIES = 3

_thread_local = threading.local()


def _external_headers():
    token = os.getenv("API_TOKEN")
    return {
        "X-API-KEY": token,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }


def _session() -> requests.Session:
    """Uma sessão HTTP por thread: reaproveita a conexão TLS entre as páginas."""
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update(_external_headers())
        _thread_local.session = session
    return session


def _get_page(url: str, params: dict):
    """GET com novas tentativas em erro de rede ou 5xx. Retorna o JSON ou None (erro definitivo)."""
    for tentativa in range(1, EXTERNAL_RETRIES + 1):
        try:
            response = _session().get(url, params=params, timeout=EXTERNAL_TIMEOUT)
        except requests.RequestException:
            if tentativa == EXTERNAL_RETRIES:
                return None
        else:
            if response.status_code == 200:
                return response.json()
            if response.status_code < 500 or tentativa == EXTERNAL_RETRIES:
                return None
        time.sleep(tentativa)  # espera progressiva: 1s, 2s
    return None


def buscar_todas_paginas(url: str):
    """
    Percorre todas as páginas da API externa, usando o tamanho de página padrão dela (sem PageSize).

    A resposta da API tem: result, currentPage (começa em 0), totalPages, totalRecords, totalItemByPage.
    A 1ª página define quantas existem; as demais (PageIndex 1..totalPages-1) são buscadas em paralelo.
    Retorna {"result": [...todos...], "totalPages", "totalRecords"} ou None se a 1ª página falhar.
    Lança ExternalApiError se alguma das páginas seguintes falhar (evita importação incompleta).
    """
    primeira = _get_page(url, {})
    if not primeira or "result" not in primeira:
        return None

    registros = list(primeira.get("result") or [])
    total_paginas = int(primeira.get("totalPages") or 0)
    # Índice devolvido pela API na 1ª página (hoje 0). Não usar "or": 0 é um valor válido.
    pagina_inicial = primeira.get("currentPage")
    pagina_inicial = 0 if pagina_inicial is None else int(pagina_inicial)
    restantes = list(range(pagina_inicial + 1, pagina_inicial + total_paginas))

    if restantes:
        with ThreadPoolExecutor(max_workers=max(1, EXTERNAL_MAX_WORKERS)) as executor:
            paginas = list(
                executor.map(
                    lambda indice: _get_page(url, {"PageIndex": indice}),
                    restantes,
                )
            )
        for indice, pagina in zip(restantes, paginas):
            if not pagina or "result" not in pagina:
                raise ExternalApiError(f"Não foi possível obter a página {indice} de {total_paginas} da API.")
            registros.extend(pagina.get("result") or [])

    return {
        "result": registros,
        "totalPages": total_paginas,
        "totalRecords": primeira.get("totalRecords"),
    }


def get_external_data():
    """Boletos: todas as páginas da API externa."""
    # url = "https://7edu-br-accountsreceiving-staging-api.educadventista.org/api/v2/cobrancas/boletos/"
    url = "https://7edu-br-accountsreceiving-api.educadventista.org/api/v2/cobrancas/boletos/"
    return buscar_todas_paginas(url)


def get_responsaveis_api():
    """Responsáveis: todas as páginas da API externa."""
    # url = "https://7edu-br-accountsreceiving-staging-api.educadventista.org/api/v2/cobrancas/responsaveis/"
    url = "https://7edu-br-accountsreceiving-api.educadventista.org/api/v2/cobrancas/responsaveis/"
    return buscar_todas_paginas(url)

def importar_responsaveis_com_boletos(page_size: int):
    # url = f"https://7edu-br-accountsreceiving-staging-api.educadventista.org/api/v2/cobrancas/responsaveis-com-boletos/?PageSize={page_size}"
    url = f"https://7edu-br-accountsreceiving-api.educadventista.org/api/v2/cobrancas/responsaveis-com-boletos/?PageSize={page_size}"


    token = os.getenv("API_TOKEN")

    headers = {
        "X-API-KEY": token,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    response = requests.get(url, headers=headers)
    if response.status_code == 200:
        return response.json()
    else:
        return None

def enviar_email():
    html_content = render_to_string("emails/email.html")

    email = EmailMultiAlternatives(
        subject="Teste envio email",
        body="Teste",
        to=["eduardodoerner@gmail.com"],
    )

    email.attach_alternative(html_content, "text/html")
    email.send()

def distribuir_parcela(parcela: AcordoParcela):
    valor_restante = parcela.valor

    dividas = Divida.objects.filter(
        acordo=parcela.acordo
    ).order_by("-dataVencimento")

    for divida in dividas:
        if valor_restante <= 0:
            break

        total_baixado = divida.baixas.aggregate(
            total=Sum("valor")
        )["total"] or Decimal(0)

        saldo = divida.valorCobranca - total_baixado

        if saldo <= 0:
            continue

        baixa = min(saldo, valor_restante)

        Baixa.objects.create(
            parcela=parcela,
            divida=divida,
            valor=baixa,
        )

        enviar_baixa_api(
            parcela=parcela,
            divida=divida,
            valor=baixa,
        )

        valor_restante -= baixa


def enviar_baixa_api(parcela: AcordoParcela, divida: Divida, valor: Decimal):
    url = "https://7edu-br-accountsreceiving-staging-api.educadventista.org/api/v2/cobrancas/boletos/recebidos/"
    # url = "https://7edu-br-accountsreceiving-api.educadventista.org/api/v2/cobrancas/boletos/recebidos/"

    token = os.getenv("API_TOKEN")

    headers = {
        "X-API-KEY": token,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }

    payload = {
        "codigoCarne": divida.codigoCobranca,
        "multa": 0,
        "juros": 0,
        "honorario": 0,
        "valorNominal": str(valor),
        "valorPago": str(valor),
        "descontoPago": 0,
        "correcaoMonetaria": 0,
        "numeroRecibo": f"{parcela.id}"
    }

    response = requests.post(url=url, json=payload, headers=headers)
    if response.status_code == 200:
        return response.json()
    else:
        return None
