from collections import defaultdict
from io import BytesIO
from pathlib import Path
from textwrap import dedent

from django.utils import timezone
from docx import Document
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.shared import Inches, Mm, Pt

from cobranca.pdf.template_carta import (
    montar_contexto_carta,
    renderizar_paragrafos_template,
)

LOGO_PATH = Path(__file__).resolve().parent / "logo" / "logo_carta.jpeg"
DEFAULT_ENDERECO = "Rua Barbosa da Cunha, 386 - Guanabara, Campinas / SP - CEP. 13.073-320"
DEFAULT_FONE = "Fone: (0XX19) 3232-5767"


def _formatar_endereco(responsavel):
    linha1 = " - ".join(part for part in [responsavel.endereco, responsavel.bairro] if part)
    cidade_uf = " - ".join(part for part in [responsavel.cidade, responsavel.uf] if part)
    linha2 = " ".join(part for part in [responsavel.cep, cidade_uf] if part)
    return linha1, linha2


def gerar_carta_entidade_word(dividas, template_texto: str | None = None):
    dividas = list(dividas)
    document = Document()

    section = document.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = Mm(20)
    section.bottom_margin = Mm(20)
    section.left_margin = Mm(20)
    section.right_margin = Mm(20)

    if not dividas:
        document.add_paragraph("Nenhuma dívida encontrada.")
        buffer = BytesIO()
        document.save(buffer)
        buffer.seek(0)
        return buffer

    footer = section.footer
    p_footer = footer.paragraphs[0]
    p_footer.alignment = WD_PARAGRAPH_ALIGNMENT.CENTER

    escritorio = dividas[0].entidade.escritorio
    endereco = (escritorio.endereco or DEFAULT_ENDERECO) if escritorio else DEFAULT_ENDERECO
    fone = (escritorio.fone or DEFAULT_FONE) if escritorio else DEFAULT_FONE
    run = p_footer.add_run(f"{endereco}\n{fone}")
    run.font.size = Pt(9)

    texto2 = dedent(
        """Tendo esgotado o prazo para pagamento no Banco Credenciado, V.Sa. deverá, dentro do prazo máximo de 5 (cinco) dias, entrar em contato com o Escritório Jurídico, que estará atendendo de segunda a sexta-feira das 9h às 12h e das 13h às 17h, pelo Telefone/WhatsApp (19) 3232-5767."""
    )
    texto3 = dedent(
        """Esgotando este prazo, e no seu silêncio, serão tomadas providências cabíveis junto aos serviços de proteção ao crédito e, posteriormente, propositura de ação judicial."""
    )
    texto4 = dedent(
        """Caso V. Sa. já tenha quitado o seu débito, queira, por gentileza, nos enviar comprovação do pagamento e desconsiderar esta comunicação."""
    )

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

            numero_aluno = lista_dividas[0].codigoAluno or ""
            escola_obj = lista_dividas[0].escola
            nome_escola = escola_obj.nome if escola_obj else "instituição de ensino"

            texto1 = dedent(
                f"""Pela presente, comunicamos V.Sa. que encontra-se em aberto o pagamento da(s) mensalidade(s) de seu filho(a) matriculado(a) no(a) {nome_escola} referente(s) aos boleto(s) vencido(s) em:"""
            )

            try:
                document.add_picture(str(LOGO_PATH), width=Inches(1.2))
            except Exception:
                pass

            p = document.add_paragraph()
            p.alignment = WD_PARAGRAPH_ALIGNMENT.LEFT
            p.add_run(f"Campinas, {hoje.strftime('%d/%m/%Y')}.")

            document.add_paragraph()

            p = document.add_paragraph()
            p.add_run("Ilmo(a). Sr(a).\n")
            p.add_run(f"{responsavel.nome} - {responsavel.cpf}\n")
            aluno_label = f"{nome_aluno} - {numero_aluno}" if numero_aluno else nome_aluno
            p.add_run(f"Aluno: {aluno_label}\n")
            if linha1:
                p.add_run(f"{linha1}\n")
            if linha2:
                p.add_run(linha2)

            document.add_paragraph()

            if template_texto is not None:
                contexto = montar_contexto_carta(responsavel, nome_aluno, lista_dividas, hoje)
                for paragrafo in renderizar_paragrafos_template(template_texto, contexto):
                    p = document.add_paragraph(paragrafo)
                    p.alignment = WD_PARAGRAPH_ALIGNMENT.JUSTIFY
                    document.add_paragraph()
            else:
                p = document.add_paragraph(texto1)
                p.alignment = WD_PARAGRAPH_ALIGNMENT.JUSTIFY

                document.add_paragraph()

                boletos = ", ".join(
                    f"{d.numeroCobranca}-{d.dataVencimento.month}-{d.dataVencimento.year}"
                    if d.dataVencimento
                    else f"{d.numeroCobranca}"
                    for d in lista_dividas
                )
                document.add_paragraph(boletos)

                document.add_paragraph()

                p = document.add_paragraph(texto2)
                p.alignment = WD_PARAGRAPH_ALIGNMENT.JUSTIFY

                document.add_paragraph()

                p = document.add_paragraph(texto3)
                p.alignment = WD_PARAGRAPH_ALIGNMENT.JUSTIFY

                document.add_paragraph()

                p = document.add_paragraph(texto4)
                p.alignment = WD_PARAGRAPH_ALIGNMENT.JUSTIFY

                document.add_paragraph()
            document.add_paragraph("Atenciosamente,")
            document.add_paragraph()
            document.add_paragraph("Cremovale Cobranças e Serviços Ltda")

            if contador_aluno < total_alunos:
                document.add_page_break()

        if contador_responsavel < total_responsaveis:
            document.add_page_break()

    buffer = BytesIO()
    document.save(buffer)
    buffer.seek(0)
    return buffer
