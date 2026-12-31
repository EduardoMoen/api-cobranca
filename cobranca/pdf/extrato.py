from io import BytesIO

from cobranca.pdf.extrato_sem_honorarios import _gerar_extrato_pdf


def gerar_extrato_pdf(responsavel, dividas) -> BytesIO:
    return _gerar_extrato_pdf(responsavel, dividas, incluir_honorarios=True)
