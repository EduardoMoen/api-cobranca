import re
from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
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

LOGO_PATH = Path(__file__).resolve().parent / "logo" / "cremovale_logo.jpeg"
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

COL_WIDTHS_SEM_HON = [88, 38, 54, 70, 76, 66, 76, 72, 36, 72, 36, 93]  # soma = 777 pt
COL_WIDTHS_COM_HON = [78, 34, 48, 64, 70, 60, 70, 64, 34, 64, 34, 72, 85]  # soma = 777 pt


def _formatar_moeda(valor) -> str:
    valor = valor or Decimal("0")
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _formatar_cpf(cpf: str | None) -> str:
    digits = re.sub(r"\D", "", cpf or "")
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return cpf or "—"


def _total_sem_honorarios(divida) -> Decimal:
    if divida.valorSubtotal is not None:
        return Decimal(divida.valorSubtotal)
    return (
        Decimal(divida.valorCorrigido or 0)
        + Decimal(divida.valorMultaJw or 0)
        + Decimal(divida.valorJuroJw or 0)
    )


def _total_com_honorarios(divida) -> Decimal:
    if getattr(divida, "valorTotal", None) is not None:
        return Decimal(divida.valorTotal)
    return _total_sem_honorarios(divida) + Decimal(getattr(divida, "valorHonorarios", None) or 0)


def _desenhar_pagina(canvas, doc, endereco: str, fone: str, data_emissao: str, subtitulo: str):
    canvas.saveState()
    width, height = doc.pagesize

    # Faixa superior azul (identidade Azure)
    canvas.setFillColor(COLOR_PRIMARY)
    canvas.rect(0, height - 4, width, 4, stroke=0, fill=1)

    # Logo à esquerda
    logo_x = 32
    try:
        logo = ImageReader(str(LOGO_PATH))
        canvas.drawImage(
            logo,
            logo_x,
            height - 74,
            width=64,
            height=56,
            preserveAspectRatio=True,
            mask="auto",
        )
    except Exception:
        pass

    # Título e subtítulo
    texto_x = logo_x + 76
    canvas.setFillColor(COLOR_TEXT)
    canvas.setFont("Helvetica-Bold", 14)
    canvas.drawString(texto_x, height - 40, "CREMOVALE COBRANÇAS E SERVIÇOS LTDA")

    canvas.setFillColor(COLOR_PRIMARY)
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(texto_x, height - 58, subtitulo)

    # Data de emissão à direita
    canvas.setFillColor(COLOR_MUTED)
    canvas.setFont("Helvetica", 8.5)
    canvas.drawRightString(width - 32, height - 40, "DATA DE EMISSÃO")
    canvas.setFillColor(COLOR_TEXT)
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawRightString(width - 32, height - 56, data_emissao)

    # Linha divisória do cabeçalho
    canvas.setStrokeColor(COLOR_BORDER)
    canvas.setLineWidth(0.75)
    canvas.line(32, height - 78, width - 32, height - 78)

    # Rodapé
    canvas.setStrokeColor(COLOR_BORDER)
    canvas.setLineWidth(0.6)
    canvas.line(32, 34, width - 32, 34)

    canvas.setFillColor(COLOR_MUTED)
    canvas.setFont("Helvetica", 8)
    canvas.drawCentredString(width / 2, 20, endereco)
    canvas.drawCentredString(width / 2, 10, fone)
    canvas.drawRightString(width - 32, 16, f"Página {doc.page}")

    canvas.restoreState()


def _montar_card_resumo(
    styles,
    responsavel,
    nome_aluno: str,
    escola_texto: str,
    data_acerto_str: str,
    qtd_titulos: int,
):
    label_style = ParagraphStyle(
        "CardLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=9,
        textColor=COLOR_MUTED,
        spaceAfter=1,
    )
    value_style = ParagraphStyle(
        "CardValue",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.8,
        leading=12,
        textColor=COLOR_TEXT,
    )
    value_plain_style = ParagraphStyle(
        "CardValuePlain",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.3,
        leading=12,
        textColor=COLOR_TEXT,
    )

    def cell(label: str, value: str, bold: bool = True):
        return [
            Paragraph(escape(label.upper()), label_style),
            Paragraph(escape(value or "—"), value_style if bold else value_plain_style),
        ]

    cpf_fmt = _formatar_cpf(responsavel.cpf)
    titulos_label = f"{qtd_titulos} título" if qtd_titulos == 1 else f"{qtd_titulos} títulos"

    card_data = [
        [
            cell("Responsável", responsavel.nome),
            cell("CPF", cpf_fmt, bold=False),
            cell("Atualizado até", data_acerto_str, bold=False),
        ],
        [
            cell("Aluno", nome_aluno),
            cell("Escola", escola_texto, bold=False),
            cell("Quantidade", titulos_label, bold=False),
        ],
    ]

    card = Table(card_data, colWidths=[355, 272, 150])
    card.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_SURFACE),
                ("BOX", (0, 0), (-1, -1), 0.75, COLOR_BORDER),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, COLOR_PRIMARY),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, COLOR_GRID),
                ("LINEAFTER", (0, 0), (1, -1), 0.5, COLOR_GRID),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return card


def _montar_faixa_total(
    styles,
    total_valor_final: Decimal,
    total_original: Decimal,
    incluir_honorarios: bool,
):
    label_style = ParagraphStyle(
        "SummaryLabel",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=COLOR_MUTED,
        alignment=TA_LEFT,
    )
    total_label_style = ParagraphStyle(
        "SummaryTotalLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12,
        textColor=COLOR_PRIMARY,
        alignment=TA_RIGHT,
    )
    total_value_style = ParagraphStyle(
        "SummaryTotalValue",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        textColor=COLOR_PRIMARY,
        alignment=TA_RIGHT,
    )

    if incluir_honorarios:
        nota = f"Valor original somado: <b>{escape(_formatar_moeda(total_original))}</b>."
        rotulo_total = "TOTAL GERAL"
    else:
        nota = (
            f"Valor original somado: <b>{escape(_formatar_moeda(total_original))}</b>  ·  "
            f"Demonstrativo emitido sem inclusão de honorários."
        )
        rotulo_total = "TOTAL GERAL (SEM HONORÁRIOS)"

    band = Table(
        [
            [
                Paragraph(nota, label_style),
                Paragraph(rotulo_total, total_label_style),
                Paragraph(escape(_formatar_moeda(total_valor_final)), total_value_style),
            ]
        ],
        colWidths=[425, 222, 130],
    )
    band.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), COLOR_PRIMARY_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.75, COLOR_PRIMARY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 12),
                ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                ("TOPPADDING", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    return band


def _gerar_extrato_pdf(responsavel, dividas, incluir_honorarios: bool) -> BytesIO:
    dividas = list(dividas)
    subtitulo = (
        "Extrato de Débitos"
        if incluir_honorarios
        else "Extrato de Débitos  ·  Sem Honorários"
    )
    doc_title = (
        f"Extrato - {responsavel.nome}"
        if incluir_honorarios
        else f"Extrato sem honorários - {responsavel.nome}"
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=32,
        rightMargin=32,
        topMargin=92,
        bottomMargin=48,
        title=doc_title,
    )
    styles = getSampleStyleSheet()
    elements = []

    hoje_str = timezone.localdate().strftime("%d/%m/%Y")

    if not dividas:
        elements.append(Paragraph("Nenhuma dívida encontrada.", styles["Normal"]))
        draw_empty = lambda c, d: _desenhar_pagina(
            c, d, DEFAULT_ENDERECO, DEFAULT_FONE, hoje_str, subtitulo
        )
        doc.build(elements, onFirstPage=draw_empty, onLaterPages=draw_empty)
        buffer.seek(0)
        return buffer

    escritorio = dividas[0].entidade.escritorio
    endereco = (escritorio.endereco or DEFAULT_ENDERECO) if escritorio else DEFAULT_ENDERECO
    fone = (escritorio.fone or DEFAULT_FONE) if escritorio else DEFAULT_FONE
    draw_page = lambda canvas, d: _desenhar_pagina(
        canvas, d, endereco, fone, hoje_str, subtitulo
    )

    dividas_por_aluno = defaultdict(list)
    for divida in dividas:
        dividas_por_aluno[divida.nomeAluno or "Não informado"].append(divida)

    total_alunos = len(dividas_por_aluno)
    contador = 0

    col_widths = COL_WIDTHS_COM_HON if incluir_honorarios else COL_WIDTHS_SEM_HON
    last_col_idx = len(col_widths) - 1

    for nome_aluno, lista_dividas in dividas_por_aluno.items():
        contador += 1
        if not lista_dividas:
            continue

        escola = lista_dividas[0].escola
        escola_texto = f"{escola.nome} - {escola.codigo}" if escola else "Não informada"

        data_acerto = next((d.dataAcertoJw for d in lista_dividas if d.dataAcertoJw), None)
        data_acerto_str = data_acerto.strftime("%d/%m/%Y") if data_acerto else "Não calculado"

        elements.append(
            _montar_card_resumo(
                styles=styles,
                responsavel=responsavel,
                nome_aluno=nome_aluno,
                escola_texto=escola_texto,
                data_acerto_str=data_acerto_str,
                qtd_titulos=len(lista_dividas),
            )
        )
        elements.append(Spacer(1, 14))

        header = [
            "Docto",
            "Ano",
            "Parcela",
            "Vencimento",
            "Valor",
            "Índice",
            "Corrigido",
            "Multa",
            "%",
            "Juros",
            "%",
        ]
        if incluir_honorarios:
            header.append("Honorários")
        header.append("Total")
        data = [header]

        total_valor = Decimal("0")
        total_corrigido = Decimal("0")
        total_multa = Decimal("0")
        total_juros = Decimal("0")
        total_honorarios = Decimal("0")
        total_final = Decimal("0")

        for divida in lista_dividas:
            valor_orig = Decimal(divida.valor_efetivo or 0)
            valor_corr = Decimal(divida.valorCorrigido or 0)
            valor_multa = Decimal(divida.valorMultaJw or 0)
            valor_juros = Decimal(divida.valorJuroJw or 0)
            valor_hon = Decimal(getattr(divida, "valorHonorarios", None) or 0)
            valor_total = (
                _total_com_honorarios(divida)
                if incluir_honorarios
                else _total_sem_honorarios(divida)
            )

            total_valor += valor_orig
            total_corrigido += valor_corr
            total_multa += valor_multa
            total_juros += valor_juros
            total_honorarios += valor_hon
            total_final += valor_total

            indice_str = f"{divida.indiceInicial:.6f}" if divida.indiceInicial is not None else "—"
            perc_multa_str = f"{divida.percentualMulta:.1f}%" if divida.percentualMulta is not None else "—"
            perc_juros_str = f"{divida.percentualJuros:.1f}%" if divida.percentualJuros is not None else "—"
            vencimento_str = divida.dataVencimento.strftime("%d/%m/%Y") if divida.dataVencimento else "—"

            row = [
                str(divida.numeroCobranca or "—"),
                str(divida.anoInicioCorrecao) if divida.anoInicioCorrecao is not None else "—",
                str(divida.parcela or "—"),
                vencimento_str,
                _formatar_moeda(divida.valor_efetivo),
                indice_str,
                _formatar_moeda(divida.valorCorrigido),
                _formatar_moeda(divida.valorMultaJw),
                perc_multa_str,
                _formatar_moeda(divida.valorJuroJw),
                perc_juros_str,
            ]
            if incluir_honorarios:
                row.append(_formatar_moeda(getattr(divida, "valorHonorarios", None)))
            row.append(_formatar_moeda(valor_total))
            data.append(row)

        totals_row = [
            "TOTAIS",
            "",
            "",
            "",
            _formatar_moeda(total_valor),
            "",
            _formatar_moeda(total_corrigido),
            _formatar_moeda(total_multa),
            "",
            _formatar_moeda(total_juros),
            "",
        ]
        if incluir_honorarios:
            totals_row.append(_formatar_moeda(total_honorarios))
        totals_row.append(_formatar_moeda(total_final))
        data.append(totals_row)

        last_row = len(data) - 1
        table = Table(data, colWidths=col_widths, repeatRows=1)

        style_cmds = [
            # Cabeçalho
            ("BACKGROUND", (0, 0), (-1, 0), COLOR_PRIMARY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, 0), 8.2 if not incluir_honorarios else 7.9),
            ("TOPPADDING", (0, 0), (-1, 0), 7),
            ("BOTTOMPADDING", (0, 0), (-1, 0), 7),
            # Corpo
            ("FONTNAME", (0, 1), (-1, last_row - 1), "Helvetica"),
            ("FONTSIZE", (0, 1), (-1, last_row - 1), 8 if not incluir_honorarios else 7.6),
            ("TEXTCOLOR", (0, 1), (-1, -1), COLOR_TEXT),
            ("TOPPADDING", (0, 1), (-1, last_row - 1), 5.5),
            ("BOTTOMPADDING", (0, 1), (-1, last_row - 1), 5.5),
            # Alinhamento: texto à esquerda, datas/ano/parcela/% ao centro, valores à direita
            ("ALIGN", (0, 0), (0, -1), "LEFT"),
            ("ALIGN", (1, 0), (3, -1), "CENTER"),
            ("ALIGN", (4, 0), (last_col_idx, -1), "RIGHT"),
            ("ALIGN", (8, 0), (8, -1), "CENTER"),
            ("ALIGN", (10, 0), (10, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            # Bordas sutis horizontais
            ("LINEBELOW", (0, 1), (-1, last_row - 1), 0.45, COLOR_GRID),
            ("BOX", (0, 0), (-1, -1), 0.75, COLOR_BORDER),
            ("LEFTPADDING", (0, 0), (-1, -1), 5 if incluir_honorarios else 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5 if incluir_honorarios else 6),
            # Linha de totais
            ("BACKGROUND", (0, last_row), (-1, last_row), COLOR_PRIMARY_LIGHT),
            ("FONTNAME", (0, last_row), (-1, last_row), "Helvetica-Bold"),
            ("FONTSIZE", (0, last_row), (-1, last_row), 8.2 if not incluir_honorarios else 7.8),
            ("TEXTCOLOR", (0, last_row), (0, last_row), COLOR_PRIMARY),
            ("TEXTCOLOR", (last_col_idx, last_row), (last_col_idx, last_row), COLOR_PRIMARY),
            ("LINEABOVE", (0, last_row), (-1, last_row), 1.1, COLOR_PRIMARY),
            ("TOPPADDING", (0, last_row), (-1, last_row), 7),
            ("BOTTOMPADDING", (0, last_row), (-1, last_row), 7),
        ]

        # Zebra striping nas linhas de dados
        for row_idx in range(1, last_row):
            if row_idx % 2 == 0:
                style_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), COLOR_SURFACE))

        table.setStyle(TableStyle(style_cmds))
        elements.append(table)

        elements.append(Spacer(1, 14))
        elements.append(
            _montar_faixa_total(
                styles,
                total_valor_final=total_final,
                total_original=total_valor,
                incluir_honorarios=incluir_honorarios,
            )
        )

        if contador < total_alunos:
            elements.append(PageBreak())

    doc.build(elements, onFirstPage=draw_page, onLaterPages=draw_page)
    buffer.seek(0)
    return buffer


def gerar_extrato_sem_honorarios_pdf(responsavel, dividas) -> BytesIO:
    return _gerar_extrato_pdf(responsavel, dividas, incluir_honorarios=False)
