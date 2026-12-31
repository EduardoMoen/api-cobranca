from collections import defaultdict
from io import BytesIO

from django.utils import timezone
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

from cobranca.pdf.carta import (
    DEFAULT_ENDERECO,
    DEFAULT_FONE,
    _desenhar_pagina_carta,
    _montar_elementos_carta,
)


def carta_por_entidade(dividas, template_texto: str | None = None) -> BytesIO:
    dividas = list(dividas)
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=44,
        rightMargin=44,
        topMargin=96,
        bottomMargin=52,
        title="Cartas de cobrança",
    )
    styles = getSampleStyleSheet()
    elements = []

    hoje = timezone.localdate()
    hoje_str = hoje.strftime("%d/%m/%Y")
    data_extenso = f"Campinas, {hoje_str}"

    if not dividas:
        elements.append(Paragraph("Nenhuma dívida encontrada.", styles["Normal"]))
        draw_empty = lambda c, d: _desenhar_pagina_carta(
            c, d, DEFAULT_ENDERECO, DEFAULT_FONE, data_extenso
        )
        doc.build(elements, onFirstPage=draw_empty, onLaterPages=draw_empty)
        buffer.seek(0)
        return buffer

    escritorio = dividas[0].entidade.escritorio
    endereco = (escritorio.endereco or DEFAULT_ENDERECO) if escritorio else DEFAULT_ENDERECO
    fone = (escritorio.fone or DEFAULT_FONE) if escritorio else DEFAULT_FONE
    draw_page = lambda canvas, d: _desenhar_pagina_carta(
        canvas, d, endereco, fone, data_extenso
    )

    dividas_por_responsavel = defaultdict(list)
    for divida in dividas:
        dividas_por_responsavel[divida.responsavel].append(divida)

    total_responsaveis = len(dividas_por_responsavel)
    contador_responsavel = 0

    for responsavel, divs_resp in dividas_por_responsavel.items():
        contador_responsavel += 1
        dividas_por_aluno = defaultdict(list)
        for divida in divs_resp:
            dividas_por_aluno[divida.nomeAluno or "Não informado"].append(divida)

        total_alunos = len(dividas_por_aluno)
        contador_aluno = 0

        for nome_aluno, lista_dividas in dividas_por_aluno.items():
            contador_aluno += 1
            if not lista_dividas:
                continue

            elements.extend(
                _montar_elementos_carta(
                    styles,
                    responsavel,
                    nome_aluno,
                    lista_dividas,
                    template_texto=template_texto,
                    hoje=hoje,
                )
            )
            if contador_aluno < total_alunos:
                elements.append(PageBreak())

        if contador_responsavel < total_responsaveis:
            elements.append(PageBreak())

    doc.build(elements, onFirstPage=draw_page, onLaterPages=draw_page)
    buffer.seek(0)
    return buffer
