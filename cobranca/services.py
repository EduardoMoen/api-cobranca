import logging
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


logger = logging.getLogger(__name__)


# Requisições simultâneas à API externa ao buscar as páginas restantes (1 = sequencial, evita WAF rate-limit)
EXTERNAL_MAX_WORKERS = int(os.getenv("EXTERNAL_API_MAX_WORKERS", "1"))
# Pausa (em segundos) entre requisições de página para evitar bloqueio por rate-limit (WAF)
EXTERNAL_PAGE_DELAY = float(os.getenv("EXTERNAL_API_DELAY", "0.35"))
EXTERNAL_TIMEOUT = int(os.getenv("EXTERNAL_API_TIMEOUT", "120"))
EXTERNAL_RETRIES = 4
# Registros por página pedidos à API externa (menos requisições que o padrão de 20)
EXTERNAL_PAGE_SIZE = int(os.getenv("EXTERNAL_API_PAGE_SIZE", "500"))

_thread_local = threading.local()


def _external_headers():
    token = (os.getenv("API_TOKEN") or "").strip()
    if not token:
        raise ExternalApiError("Variável API_TOKEN não configurada no servidor.")
    return {
        "X-API-KEY": token,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; CremovaleCobranca/1.0)",
    }


def _session() -> requests.Session:
    """Uma sessão HTTP por thread: reaproveita a conexão TLS e atualiza os headers."""
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        _thread_local.session = session
    session.headers.update(_external_headers())
    return session


def _get_page_detalhado(url: str, params: dict):
    """
    GET com novas tentativas em erro de rede, 429 (limite de requisições) e 5xx.
    Retorna (json, None) em sucesso ou (None, "motivo") em erro definitivo.
    """
    motivo = "erro desconhecido"
    for tentativa in range(1, EXTERNAL_RETRIES + 1):
        espera = tentativa  # espera progressiva: 1s, 2s, 3s...
        try:
            response = _session().get(url, params=params, timeout=EXTERNAL_TIMEOUT)
        except requests.RequestException as e:
            motivo = f"falha de conexão: {e.__class__.__name__}"
        else:
            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError:
                    return None, "resposta 200 que não é JSON"
                if not isinstance(data, dict) or "result" not in data:
                    return None, "resposta 200 sem o campo 'result'"
                return data, None

            corpo = (response.text or "").strip().replace("\n", " ")[:300]
            motivo = f"HTTP {response.status_code}" + (f": {corpo}" if corpo else "")
            if response.status_code != 429 and response.status_code < 500:
                return None, motivo  # 4xx (exceto 429) não melhora repetindo
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                espera = min(int(retry_after), 30)
        if tentativa < EXTERNAL_RETRIES:
            time.sleep(espera)
    return None, motivo


def _get_page(url: str, params: dict):
    """Compatibilidade: retorna só o JSON (ou None)."""
    return _get_page_detalhado(url, params)[0]


def _recuperar_por_registro(url: str, indice: int, por_pagina: int, total_registros: int, extra_params: dict | None = None):
    """
    Página que falha sempre (ex.: um registro com problema do lado da API):
    busca registro a registro (PageSize=1) para aproveitar todos os que vierem.
    Retorna (registros, [{"posicao", "motivo"}...] dos que não vieram).
    """
    registros, perdidos = [], []
    inicio = indice * por_pagina
    for posicao in range(inicio, min(inicio + por_pagina, total_registros)):
        if EXTERNAL_PAGE_DELAY > 0:
            time.sleep(EXTERNAL_PAGE_DELAY)
        data, motivo = _get_page_detalhado(url, {**(extra_params or {}), "PageIndex": posicao, "PageSize": 1})
        if data is None:
            perdidos.append({"posicao": posicao + 1, "pagina": indice, "motivo": motivo})
        else:
            registros.extend(data.get("result") or [])
    return registros, perdidos


def buscar_todas_paginas(url: str, page_size: int = EXTERNAL_PAGE_SIZE, extra_params: dict | None = None):
    """
    Percorre todas as páginas da API externa, pedindo page_size registros por página.

    A resposta da API tem: result, currentPage (começa em 0), totalPages, totalRecords, totalItemByPage.
    1. A 1ª página define quantas existem; as demais (PageIndex 1..totalPages-1) vêm em paralelo.
    2. Páginas que falharam são tentadas de novo, uma de cada vez (alivia limite de requisições).
    3. Se ainda falharem, são buscadas registro a registro; o que não vier é listado em "nao_obtidos".

    extra_params (ex.: {"StatusCobranca": 2}) vai em todas as requisições, junto com PageIndex/PageSize.

    Retorna {"result", "totalPages", "totalRecords", "nao_obtidos"} ou None se a 1ª página falhar.
    """
    extras = dict(extra_params or {})

    def params(**kw):
        return {**extras, **kw}

    primeira, motivo = _get_page_detalhado(url, params(PageIndex=0, PageSize=page_size))
    usar_page_size = True
    if primeira is None and page_size > 20:
        logger.warning(
            "Falha ao obter 1ª página com PageSize=%s (%s); tentando novamente sem PageSize.",
            page_size,
            motivo,
        )
        if EXTERNAL_PAGE_DELAY > 0:
            time.sleep(EXTERNAL_PAGE_DELAY)
        primeira_padrao, motivo_padrao = _get_page_detalhado(url, params(PageIndex=0))
        if primeira_padrao is not None:
            primeira = primeira_padrao
            usar_page_size = False
        else:
            motivo = f"{motivo} | sem PageSize: {motivo_padrao}"

    if primeira is None:
        # Quem chama (_importar_da_api e a importação com boletos) devolve 502 com este motivo
        raise ExternalApiError(f"Não foi possível obter a 1ª página da API: {motivo}")

    def page_params(indice: int):
        return params(PageIndex=indice, PageSize=page_size) if usar_page_size else params(PageIndex=indice)

    total_paginas = int(primeira.get("totalPages") or 0)
    total_registros = int(primeira.get("totalRecords") or 0)
    por_pagina = int(primeira.get("totalItemByPage") or len(primeira.get("result") or []) or 20)
    # Índice devolvido pela API na 1ª página (hoje 0). Não usar "or": 0 é um valor válido.
    pagina_inicial = primeira.get("currentPage")
    pagina_inicial = 0 if pagina_inicial is None else int(pagina_inicial)

    paginas = {pagina_inicial: list(primeira.get("result") or [])}
    restantes = list(range(pagina_inicial + 1, pagina_inicial + total_paginas))

    # 1) Sequencial (padrão, com pausa para evitar rate-limit) ou em paralelo se configurado
    falhas = {}
    if restantes:
        if EXTERNAL_MAX_WORKERS <= 1:
            resultados = []
            for i in restantes:
                if EXTERNAL_PAGE_DELAY > 0:
                    time.sleep(EXTERNAL_PAGE_DELAY)
                resultados.append(_get_page_detalhado(url, page_params(i)))
        else:
            with ThreadPoolExecutor(max_workers=EXTERNAL_MAX_WORKERS) as executor:
                resultados = list(
                    executor.map(
                        lambda i: _get_page_detalhado(url, page_params(i)),
                        restantes,
                    )
                )
        for indice, (data, motivo) in zip(restantes, resultados):
            if data is None:
                falhas[indice] = motivo
            else:
                paginas[indice] = list(data.get("result") or [])

    # 2) De novo, uma de cada vez
    for indice in list(falhas):
        if EXTERNAL_PAGE_DELAY > 0:
            time.sleep(EXTERNAL_PAGE_DELAY)
        data, motivo = _get_page_detalhado(url, page_params(indice))
        if data is None:
            falhas[indice] = motivo
        else:
            paginas[indice] = list(data.get("result") or [])
            del falhas[indice]

    # 3) Registro a registro
    nao_obtidos = []
    for indice in list(falhas):
        recuperados, perdidos = _recuperar_por_registro(
            url, indice - pagina_inicial, por_pagina, total_registros, extras
        )
        paginas[indice] = recuperados
        nao_obtidos.extend(perdidos)

    if nao_obtidos and len(nao_obtidos) >= total_registros:
        raise ExternalApiError("Nenhum registro pôde ser obtido da API.")

    registros = [r for indice in sorted(paginas) for r in paginas[indice]]
    return {
        "result": registros,
        "totalPages": total_paginas,
        "totalRecords": total_registros,
        "nao_obtidos": nao_obtidos,
        "paginas_com_falha": {str(i): m for i, m in falhas.items()},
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

def importar_responsaveis_com_boletos(status: int):
    """Responsáveis com boletos do StatusCobranca informado: todas as páginas da API externa."""
    # url = "https://7edu-br-accountsreceiving-staging-api.educadventista.org/api/v2/cobrancas/responsaveis-com-boletos/"
    url = "https://7edu-br-accountsreceiving-api.educadventista.org/api/v2/cobrancas/responsaveis-com-boletos/"
    return buscar_todas_paginas(url, extra_params={"StatusCobranca": status})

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

        saldo = divida.valor_efetivo - total_baixado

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

    headers = _external_headers()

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

    try:
        response = requests.post(
            url=url,
            json=payload,
            headers=headers,
            timeout=EXTERNAL_TIMEOUT,
        )
    except requests.RequestException as e:
        logger.warning(
            "Falha de conexão ao enviar baixa da parcela %s (dívida %s): %s",
            parcela.id,
            divida.id,
            e,
        )
        return None

    if response.status_code == 200:
        return response.json()

    logger.warning(
        "API externa recusou baixa da parcela %s (dívida %s): HTTP %s - %s",
        parcela.id,
        divida.id,
        response.status_code,
        (response.text or "")[:300],
    )
    return None
