from collections import defaultdict
from io import BytesIO
from pathlib import Path

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

LOGO_PATH = Path(__file__).resolve().parent / "logo" / "logo_carta.jpeg"
DEFAULT_ENDERECO = "Rua Barbosa da Cunha, 386 - Guanabara, Campinas / SP - CEP. 13.073-320"
DEFAULT_FONE = "Fone: (0XX19) 3232-5767"


def cabecalho(canvas, doc, endereco=DEFAULT_ENDERECO, fone=DEFAULT_FONE):
    canvas.saveState()
    width, height = doc.pagesize

    try:
        logo = ImageReader(str(LOGO_PATH))
        canvas.drawImage(
            logo,
            62,
            height - 120,
            width=100,
            height=100,
            preserveAspectRatio=True,
            mask="auto",
        )
    except Exception:
        pass

    canvas.setStrokeColor(colors.grey)
    canvas.line(30, 32, width - 30, 32)
    canvas.setFont("Helvetica", 10)
    canvas.drawCentredString(width / 2, 20, endereco)
    canvas.drawCentredString(width / 2, 10, fone)

    canvas.restoreState()


def _formatar_endereco(responsavel):
    linha1 = " - ".join(part for part in [responsavel.endereco, responsavel.bairro] if part)
    cidade_uf = " - ".join(part for part in [responsavel.cidade, responsavel.uf] if part)
    linha2 = " ".join(part for part in [responsavel.cep, cidade_uf] if part)
    return linha1, linha2


def carta_por_entidade(dividas):
    dividas = list(dividas)
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()

    texto_style = ParagraphStyle(
        name="Texto",
        parent=styles["Normal"],
        alignment=TA_JUSTIFY,
    )

    elements = []

    if not dividas:
        elements.append(Paragraph("Nenhuma dívida encontrada.", styles["Normal"]))
        doc.build(elements, onFirstPage=cabecalho, onLaterPages=cabecalho)
        buffer.seek(0)
        return buffer

    escritorio = dividas[0].entidade.escritorio
    endereco = (escritorio.endereco or DEFAULT_ENDERECO) if escritorio else DEFAULT_ENDERECO
    fone = (escritorio.fone or DEFAULT_FONE) if escritorio else DEFAULT_FONE
    draw_header = lambda canvas, d: cabecalho(canvas, d, endereco, fone)

    texto2 = """
        Tendo esgotado o prazo para pagamento no Banco Credenciado, V.Sa. deverá, dentro do prazo
        de 5 (cinco) dias, entrar em contato com o Escritório Jurídico, à Rua Barbosa da Cunha, 386 –
        Guanabara, Campinas/SP, que estará atendendo de segunda à sexta-feira das 9:00 às 12:00 h e
        das 13:00 às 17:00 h, ou pelo Fone (19) 3232-5767 e celulares corporativos (19) 98199-7126 e
        (19) 99392-1431.
    """
    texto3 = """
        Caso V. Sa. já tenha pago a(s) mensalidade(s) em questão, queira por gentileza, desconsiderar
        esta comunicação.
    """

    dividas_por_responsavel = defaultdict(list)
    for divida in dividas:
        dividas_por_responsavel[divida.responsavel].append(divida)

    total_responsaveis = len(dividas_por_responsavel)
    contador_responsavel = 0
    hoje = timezone.localdate()

    for responsavel, divs_resp in dividas_por_responsavel.items():
        contador_responsavel += 1
        dividas_por_aluno = defaultdict(list)
        for divida in divs_resp:
            dividas_por_aluno[divida.nomeAluno or "Não informado"].append(divida)

        total_alunos = len(dividas_por_aluno)
        contador_aluno = 0
        linha1, linha2 = _formatar_endereco(responsavel)

        for nome_aluno, lista_dividas in dividas_por_aluno.items():
            contador_aluno += 1
            if not lista_dividas:
                continue

            numero_aluno = lista_dividas[0].codigoAluno or ""
            escola_obj = lista_dividas[0].escola
            nome_escola = escola_obj.nome if escola_obj else "instituição de ensino"
            ano_divida = lista_dividas[0].ano or (
                lista_dividas[0].dataVencimento.year if lista_dividas[0].dataVencimento else ""
            )
            trecho_ano = f" no ano de {ano_divida}" if ano_divida else ""
            texto1 = (
                f"Pela presente comunicamos V.Sa. que, encontra-se em aberto o pagamento da(s) "
                f"mensalidade(s) de seu filho(a) matriculado(a) no(a) {nome_escola}{trecho_ano}, "
                f"referente(s) aos boleto(s) vencido(s):"
            )

            elements.append(Spacer(1, 40))
            elements.append(Paragraph(f"Campinas, {hoje.strftime('%d/%m/%Y')}."))
            elements.append(Spacer(1, 40))

            elements.append(Paragraph("Ilmo(a). Sr(a)."))
            elements.append(Paragraph(f"{responsavel.nome}"))
            aluno_label = f"{nome_aluno} - {numero_aluno}" if numero_aluno else nome_aluno
            elements.append(Paragraph(f"Aluno: {aluno_label}"))
            if linha1:
                elements.append(Paragraph(linha1))
            if linha2:
                elements.append(Paragraph(linha2))

            elements.append(Spacer(1, 40))
            elements.append(Paragraph(texto1, texto_style))
            elements.append(Spacer(1, 30))

            texto4 = ", ".join(d.numeroCobranca for d in lista_dividas if d.numeroCobranca)
            elements.append(Paragraph(f"{texto4};"))

            elements.append(Spacer(1, 30))
            elements.append(Paragraph(texto2, texto_style))
            elements.append(Spacer(1, 30))
            elements.append(Paragraph(texto3, texto_style))
            elements.append(Spacer(1, 80))
            elements.append(Paragraph("Atenciosamente,"))
            elements.append(Spacer(1, 100))
            elements.append(Paragraph("Cremovale Cobranças e Serviços Ltda"))

            if contador_aluno < total_alunos:
                elements.append(PageBreak())

        if contador_responsavel < total_responsaveis:
            elements.append(PageBreak())

    doc.build(
        elements,
        onFirstPage=draw_header,
        onLaterPages=draw_header,
    )

    buffer.seek(0)
    return buffer
