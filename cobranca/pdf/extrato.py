from collections import defaultdict
from io import BytesIO
from pathlib import Path

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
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


def formatar_moeda(valor):
    valor = valor or 0
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def cabecalho(canvas, doc, endereco=DEFAULT_ENDERECO, fone=DEFAULT_FONE):
    canvas.saveState()
    width, height = doc.pagesize

    try:
        logo = ImageReader(str(LOGO_PATH))
        canvas.drawImage(
            logo,
            30,
            height - 100,
            width=100,
            height=100,
            preserveAspectRatio=True,
            mask="auto",
        )
    except Exception:
        pass

    canvas.setFont("Helvetica-Bold", 18)
    canvas.drawCentredString(width / 2, height - 40, "CREMOVALE COBRANÇAS E SERVIÇOS LTDA")
    canvas.drawCentredString(width / 2, height - 70, "Extrato de Débitos")

    canvas.setStrokeColor(colors.grey)
    canvas.line(30, height - 85, width - 30, height - 85)

    canvas.setFont("Helvetica", 10)
    canvas.drawCentredString(width / 2, 20, endereco)
    canvas.drawCentredString(width / 2, 10, fone)

    canvas.restoreState()


def gerar_extrato_pdf(responsavel, dividas):
    dividas = list(dividas)
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4))
    elements = []
    styles = getSampleStyleSheet()

    if not dividas:
        elements.append(Paragraph("Nenhuma dívida encontrada.", styles["Normal"]))
        doc.build(elements, onFirstPage=cabecalho, onLaterPages=cabecalho)
        buffer.seek(0)
        return buffer

    escritorio = dividas[0].entidade.escritorio
    endereco = (escritorio.endereco or DEFAULT_ENDERECO) if escritorio else DEFAULT_ENDERECO
    fone = (escritorio.fone or DEFAULT_FONE) if escritorio else DEFAULT_FONE
    draw_header = lambda canvas, d: cabecalho(canvas, d, endereco, fone)

    dividas_por_aluno = defaultdict(list)
    for divida in dividas:
        dividas_por_aluno[divida.nomeAluno or "Não informado"].append(divida)

    total_alunos = len(dividas_por_aluno)
    contador = 0
    hoje = timezone.localdate()

    for nome_aluno, lista_dividas in dividas_por_aluno.items():
        contador += 1
        if not lista_dividas:
            continue

        escola = lista_dividas[0].escola
        escola_texto = f"{escola.nome} - {escola.codigo}" if escola else "Não informada"

        data_acerto = next((d.dataAcertoJw for d in lista_dividas if d.dataAcertoJw), None)
        data_acerto_str = data_acerto.strftime("%d/%m/%Y") if data_acerto else "Não calculado"

        elements.append(Spacer(1, 0.4 * inch))

        info_style = ParagraphStyle(
            "info_style",
            parent=styles["Normal"],
            fontSize=12,
            leading=15,
        )

        elements.append(Paragraph(f"<b>CPF:</b> {responsavel.cpf}", info_style))
        elements.append(Paragraph(f"<b>Responsável:</b> {responsavel.nome}", info_style))
        elements.append(Spacer(1, 0.3 * inch))
        elements.append(Paragraph(f"<b>Escola:</b> {escola_texto}", info_style))
        elements.append(Paragraph(f"<b>Aluno:</b> {nome_aluno}", info_style))
        elements.append(Spacer(1, 0.5 * inch))

        elements.append(
            Paragraph(
                f"<b>Atualizado até:</b> {data_acerto_str}",
                styles["Normal"],
            )
        )
        elements.append(Spacer(1, 0.2 * inch))

        data = [
            [
                "Docto",
                "Ano",
                "Parcela",
                "Valor",
                "Vencimento",
                "Corrigido",
                "Indice",
                "Multa",
                "%",
                "Juros",
                "%",
                "Honorarios",
                "Total",
            ]
        ]

        total_valor = 0
        total_corrigido = 0
        total_multa = 0
        total_juros = 0
        total_honorarios = 0
        total_valor_final = 0

        for divida in lista_dividas:
            total_valor += divida.valorCobranca or 0
            total_corrigido += divida.valorCorrigido or 0
            total_multa += divida.valorMultaJw or 0
            total_juros += divida.valorJuroJw or 0
            total_honorarios += divida.valorHonorarios or 0
            total_valor_final += divida.valorTotal or 0

            indice_str = f"{divida.indiceInicial:.6f}" if divida.indiceInicial is not None else "—"
            perc_multa_str = f"{divida.percentualMulta:.1f}" if divida.percentualMulta is not None else "—"
            perc_juros_str = f"{divida.percentualJuros:.1f}" if divida.percentualJuros is not None else "—"
            vencimento_str = divida.dataVencimento.strftime("%d/%m/%Y") if divida.dataVencimento else "—"

            data.append(
                [
                    divida.numeroCobranca,
                    divida.anoInicioCorrecao if divida.anoInicioCorrecao is not None else "—",
                    divida.parcela or "—",
                    formatar_moeda(divida.valorCobranca),
                    vencimento_str,
                    formatar_moeda(divida.valorCorrigido),
                    indice_str,
                    formatar_moeda(divida.valorMultaJw),
                    perc_multa_str,
                    formatar_moeda(divida.valorJuroJw),
                    perc_juros_str,
                    formatar_moeda(divida.valorHonorarios),
                    formatar_moeda(divida.valorTotal),
                ]
            )

        data.append(
            [
                "TOTAIS",
                "",
                "",
                formatar_moeda(total_valor),
                "",
                formatar_moeda(total_corrigido),
                "",
                formatar_moeda(total_multa),
                "",
                formatar_moeda(total_juros),
                "",
                formatar_moeda(total_honorarios),
                formatar_moeda(total_valor_final),
            ]
        )

        table = Table(data)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                    ("GRID", (0, 0), (-1, -1), 1, colors.black),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ]
            )
        )

        elements.append(table)
        elements.append(Spacer(1, 0.2 * inch))
        elements.append(
            Paragraph(
                f"<b>Impresso em:</b> {hoje.strftime('%d/%m/%Y')}",
                styles["Normal"],
            )
        )

        if contador < total_alunos:
            elements.append(PageBreak())

    doc.build(
        elements,
        onFirstPage=draw_header,
        onLaterPages=draw_header,
    )
    buffer.seek(0)
    return buffer
