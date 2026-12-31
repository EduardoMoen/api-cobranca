import re

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")


def _formatar_cpf(cpf: str | None) -> str:
    digits = re.sub(r"\D", "", cpf or "")
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return cpf or ""


def _formatar_endereco(responsavel) -> str:
    linha1 = " - ".join(part for part in [responsavel.endereco, responsavel.bairro] if part)
    cidade_uf = " - ".join(part for part in [responsavel.cidade, responsavel.uf] if part)
    linha2 = " ".join(part for part in [responsavel.cep, cidade_uf] if part)
    return " · ".join(part for part in [linha1, linha2] if part)


def montar_contexto_carta(responsavel, nome_aluno: str, lista_dividas, hoje) -> dict[str, str]:
    primeira = lista_dividas[0]
    escola_obj = primeira.escola
    entidade_obj = primeira.entidade
    escritorio_obj = entidade_obj.escritorio if entidade_obj else None

    ano_divida = primeira.ano or (
        primeira.dataVencimento.year if primeira.dataVencimento else ""
    )
    boletos = ", ".join(d.numeroCobranca for d in lista_dividas if d.numeroCobranca)
    boletos_com_vencimento = ", ".join(
        f"{d.numeroCobranca}-{d.dataVencimento.month}-{d.dataVencimento.year}"
        if d.dataVencimento
        else f"{d.numeroCobranca}"
        for d in lista_dividas
        if d.numeroCobranca
    )

    return {
        "responsavel_nome": responsavel.nome or "",
        "responsavel_cpf": _formatar_cpf(responsavel.cpf),
        "responsavel_endereco": _formatar_endereco(responsavel),
        "aluno_nome": nome_aluno or "",
        "aluno_codigo": str(primeira.codigoAluno or ""),
        "escola_nome": escola_obj.nome if escola_obj else "",
        "escola_codigo": str(escola_obj.codigo or "") if escola_obj else "",
        "entidade_nome": entidade_obj.nome if entidade_obj else "",
        "ano": str(ano_divida),
        "boletos": boletos,
        "boletos_com_vencimento": boletos_com_vencimento,
        "data_hoje": hoje.strftime("%d/%m/%Y"),
        "escritorio_nome": escritorio_obj.nome if escritorio_obj else "",
        "escritorio_endereco": (escritorio_obj.endereco or "") if escritorio_obj else "",
        "escritorio_fone": (escritorio_obj.fone or "") if escritorio_obj else "",
        "escritorio_email": (escritorio_obj.email or "") if escritorio_obj else "",
    }


def renderizar_paragrafos_template(texto_template: str, contexto: dict[str, str]) -> list[str]:
    """Substitui variáveis {{chave}} (case-insensitive) e separa parágrafos por linhas em branco."""
    ctx_lower = {k.lower(): v for k, v in contexto.items()}

    def _replace(match: re.Match) -> str:
        chave = match.group(1).lower()
        return ctx_lower[chave] if chave in ctx_lower else match.group(0)

    texto = _VAR_PATTERN.sub(_replace, texto_template.replace("\r\n", "\n"))
    return [p.strip() for p in re.split(r"\n\s*\n", texto) if p.strip()]
