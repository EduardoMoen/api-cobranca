import re
from collections import defaultdict
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from cobranca.pdf.template_carta import (
    montar_contexto_carta,
    renderizar_paragrafos_template,
)

LOGO_PATH = Path(__file__).resolve().parent / "logo" / "logo_carta.jpeg"
DEFAULT_ENDERECO = "Rua Barbosa da Cunha, 386 - Guanabara, Campinas / SP - CEP. 13.073-320"
DEFAULT_FONE = "Fone: (0XX19) 3232-5767"

# Paleta alinhada ao tema Azure / Material do sistema
COLOR_PRIMARY = colors.HexColor("#0B4F8A")
COLOR_PRIMARY_LIGHT = colors.HexColor("#EEF4FA")
COLOR_SURFACE = colors.HexColor("#F7F9FB")
COLOR_BORDER = colors.HexColor("#D3DCE6")
COLOR_GRID = colors.HexColor("#E2E8F0")
COLOR_TEXT = colors.HexColor("#1A2332")
COLOR_MUTED = colors.HexColor("#5A6778")

CONTENT_WIDTH = 507  # A4 retrato (595.28 pt) - margens 44 + 44


def _formatar_cpf(cpf: str | None) -> str:
    digits = re.sub(r"\D", "", cpf or "")
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return cpf or "—"


def _formatar_endereco(responsavel) -> str:
    linha1 = " - ".join(part for part in [responsavel.endereco, responsavel.bairro] if part)
    cidade_uf = " - ".join(part for part in [responsavel.cidade, responsavel.uf] if part)
    linha2 = " ".join(part for part in [responsavel.cep, cidade_uf] if part)
    return " · ".join(part for part in [linha1, linha2] if part) or "Não informado"


def _desenhar_pagina_carta(canvas, doc, endereco: str, fone: str, data_extenso: str):
    canvas.saveState()
    width, height = doc.pagesize

    # Faixa superior azul
    canvas.setFillColor(COLOR_PRIMARY)
    canvas.rect(0, height - 4, width, 4, stroke=0, fill=1)

    # Logo à esquerda
    left_x = 44
    try:
        logo = ImageReader(str(LOGO_PATH))
        canvas.drawImage(
            logo,
            left_x,
            height - 74,
            width=62,
            height=54,
            preserveAspectRatio=True,
            mask="auto",
        )
    except Exception:
        pass

    # Título e subtítulo
    texto_x = left_x + 74
    canvas.setFillColor(COLOR_TEXT)
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawString(texto_x, height - 40, "CREMOVALE COBRANÇAS E SERVIÇOS LTDA")

    canvas.setFillColor(COLOR_PRIMARY)
    canvas.setFont("Helvetica-Bold", 9.8)
    canvas.drawString(texto_x, height - 56, "Notificação de Cobrança")

    # Data à direita
    canvas.setFillColor(COLOR_MUTED)
    canvas.setFont("Helvetica", 7.8)
    canvas.drawRightString(width - 44, height - 40, "DATA")
    canvas.setFillColor(COLOR_TEXT)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawRightString(width - 44, height - 55, data_extenso)

    # Linha divisória do cabeçalho
    canvas.setStrokeColor(COLOR_BORDER)
    canvas.setLineWidth(0.75)
    canvas.line(44, height - 78, width - 44, height - 78)

    # Rodapé
    canvas.setStrokeColor(COLOR_BORDER)
    canvas.setLineWidth(0.6)
    canvas.line(44, 38, width - 44, 38)

    canvas.setFillColor(COLOR_MUTED)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(44, 24, endereco)
    canvas.drawString(44, 13, fone)
    canvas.drawRightString(width - 44, 18, f"Página {doc.page}")

    canvas.restoreState()


def _montar_elementos_carta(
    styles,
    responsavel,
    nome_aluno: str,
    lista_dividas,
    template_texto: str | None = None,
    hoje=None,
):
    label_style = ParagraphStyle(
        "CartaLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=9,
        textColor=COLOR_MUTED,
        spaceAfter=1,
    )
    value_bold = ParagraphStyle(
        "CartaValueBold",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.8,
        leading=12.5,
        textColor=COLOR_TEXT,
    )
    value_plain = ParagraphStyle(
        "CartaValuePlain",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.2,
        leading=12.5,
        textColor=COLOR_TEXT,
    )
    body_style = ParagraphStyle(
        "CartaBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10.2,
        leading=15.5,
        textColor=COLOR_TEXT,
        alignment=TA_JUSTIFY,
    )
    boletos_label = ParagraphStyle(
        "BoletosLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=10,
        textColor=COLOR_PRIMARY,
        spaceAfter=3,
    )
    boletos_style = ParagraphStyle(
        "BoletosList",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=14,
        textColor=COLOR_TEXT,
    )
    saudacao_style = ParagraphStyle(
        "Saudacao",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=14,
        textColor=COLOR_TEXT,
    )
    assinatura_nome = ParagraphStyle(
        "AssinaturaNome",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=14,
        textColor=COLOR_PRIMARY,
    )

    def cell(label: str, value: str, bold: bool = True):
        return [
            Paragraph(escape(label.upper()), label_style),
            Paragraph(escape(value or "—"), value_bold if bold else value_plain),
        ]

    numero_aluno = lista_dividas[0].codigoAluno or ""
    aluno_label = f"{nome_aluno} - {numero_aluno}" if numero_aluno else nome_aluno
    escola_obj = lista_dividas[0].escola
    nome_escola = escola_obj.nome if escola_obj else "instituição de ensino"
    ano_divida = lista_dividas[0].ano or (
        lista_dividas[0].dataVencimento.year if lista_dividas[0].dataVencimento else ""
    )
    trecho_ano = f" no ano de {ano_divida}" if ano_divida else ""

    # Card de destinatário
    card_data = [
        [cell("Ilmo(a). Sr(a). · Responsável", responsavel.nome), cell("CPF", _formatar_cpf(responsavel.cpf), bold=False)],
        [cell("Aluno", aluno_label), cell("Escola", nome_escola, bold=False)],
        [cell("Endereço", _formatar_endereco(responsavel), bold=False), ""],
    ]
    card = Table(card_data, colWidths=[357, 150])
    card.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 2), (1, 2)),
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.75, COLOR_BORDER),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, COLOR_PRIMARY),
                ("LINEBELOW", (0, 0), (-1, 1), 0.5, COLOR_GRID),
                ("LINEAFTER", (0, 0), (0, 1), 0.5, COLOR_GRID),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )

    if template_texto is not None:
        contexto = montar_contexto_carta(
            responsavel,
            nome_aluno,
            lista_dividas,
            hoje or timezone.localdate(),
        )
        paragrafos = renderizar_paragrafos_template(template_texto, contexto)
        corpo_elements = []
        for idx, paragrafo in enumerate(paragrafos):
            if idx > 0:
                corpo_elements.append(Spacer(1, 14))
            html = escape(paragrafo).replace("\n", "<br/>")
            corpo_elements.append(Paragraph(html, body_style))

        return [
            Spacer(1, 8),
            card,
            Spacer(1, 28),
            *corpo_elements,
            Spacer(1, 56),
            Paragraph("Atenciosamente,", body_style),
            Spacer(1, 44),
            Table(
                [[""]],
                colWidths=[220],
                hAlign="LEFT",
                style=TableStyle([("LINEABOVE", (0, 0), (0, 0), 0.75, COLOR_BORDER)]),
            ),
            Spacer(1, 4),
            Paragraph("Cremovale Cobranças e Serviços Ltda", assinatura_nome),
        ]

    texto1 = (
        f"Pela presente comunicamos V.Sa. que, encontra-se em aberto o pagamento da(s) "
        f"mensalidade(s) de seu filho(a) matriculado(a) no(a) <b>{escape(nome_escola)}</b>{escape(trecho_ano)}, "
        f"referente(s) ao(s) boleto(s) vencido(s):"
    )
    texto2 = (
        "Tendo esgotado o prazo para pagamento no Banco Credenciado, V.Sa. deverá, dentro do prazo "
        "de 5 (cinco) dias, entrar em contato com o Escritório Jurídico, à Rua Barbosa da Cunha, 386 – "
        "Guanabara, Campinas/SP, que estará atendendo de segunda à sexta-feira das 9:00 às 12:00 h e "
        "das 13:00 às 17:00 h, ou pelo Fone (19) 3232-5767 e celulares corporativos (19) 98199-7126 e "
        "(19) 99392-1431."
    )
    texto3 = (
        "Caso V. Sa. já tenha pago a(s) mensalidade(s) em questão, queira por gentileza, desconsiderar "
        "esta comunicação."
    )

    boletos = ", ".join(d.numeroCobranca for d in lista_dividas if d.numeroCobranca)
    boletos_box = Table(
        [
            [
                [
                    Paragraph("BOLETO(S) EM ABERTO", boletos_label),
                    Paragraph(escape(f"{boletos};" if boletos else "—"), boletos_style),
                ]
            ]
        ],
        colWidths=[CONTENT_WIDTH],
    )
    boletos_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_PRIMARY_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, COLOR_BORDER),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, COLOR_PRIMARY),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )

    return [
        Spacer(1, 8),
        card,
        Spacer(1, 28),
        Paragraph("Prezado(a) Responsável,", saudacao_style),
        Spacer(1, 14),
        Paragraph(texto1, body_style),
        Spacer(1, 18),
        boletos_box,
        Spacer(1, 20),
        Paragraph(texto2, body_style),
        Spacer(1, 16),
        Paragraph(texto3, body_style),
        Spacer(1, 56),
        Paragraph("Atenciosamente,", body_style),
        Spacer(1, 44),
        Table(
            [[""]],
            colWidths=[220],
            hAlign="LEFT",
            style=TableStyle([("LINEABOVE", (0, 0), (0, 0), 0.75, COLOR_BORDER)]),
        ),
        Spacer(1, 4),
        Paragraph("Cremovale Cobranças e Serviços Ltda", assinatura_nome),
    ]


def gerar_carta_pdf(responsavel, dividas, template_texto: str | None = None) -> BytesIO:
    dividas = list(dividas)
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=44,
        rightMargin=44,
        topMargin=96,
        bottomMargin=52,
        title=f"Carta de cobrança - {responsavel.nome}",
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

    dividas_por_aluno = defaultdict(list)
    for divida in dividas:
        dividas_por_aluno[divida.nomeAluno or "Não informado"].append(divida)

    total_alunos = len(dividas_por_aluno)
    contador = 0

    for nome_aluno, lista_dividas in dividas_por_aluno.items():
        contador += 1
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
        if contador < total_alunos:
            elements.append(PageBreak())

    doc.build(elements, onFirstPage=draw_page, onLaterPages=draw_page)
    buffer.seek(0)
    return buffer
