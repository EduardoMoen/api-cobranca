import csv
import datetime
import io
import re
from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from cobranca.models import (
    BoletoImportacao,
    Divida,
    Entidade,
    Escola,
    Responsavel,
    ResponsavelImportacao,
    TelefoneImportacao,
    TipoCobranca,
)
from cobranca.serializers import ResponsavelImportacaoSerializer
from cobranca.services import ExternalApiError, importar_responsaveis_com_boletos

IMPORT_BATCH_SIZE = 1000
MAX_ERROS_RETORNADOS = 20

CPF_REGEX = re.compile(r"\D")

IDX_ESCOLA = 1
IDX_CPF = 2
IDX_NOME = 3
IDX_RG = 4
IDX_ENDERECO = 5
IDX_NUMERO_CASA = 6
IDX_BAIRRO = 8
IDX_CIDADE = 9
IDX_UF = 10
IDX_CEP = 11
IDX_TELEFONES = 12
IDX_NUMERO_COBRANCA = 15
IDX_DATA_VENCIMENTO = 16
IDX_VALOR_ACAO = 17
IDX_VALOR = 18
IDX_CODIGO_ALUNO = 19
IDX_NOME_ALUNO = 20
IDX_SERIE = 21


def limpar_cpf(value):
    return CPF_REGEX.sub("", value or "")


def formatar_data(data_str):
    if not data_str:
        return None

    return datetime.datetime.strptime(data_str, "%d/%m/%Y").date()


def formatar_valor(valor):
    if not valor:
        return None

    valor = valor.replace(".", "").replace(",", ".")
    return Decimal(valor)


def formata_serie(turma_string):
    if not turma_string:
        return ""

    turma_string = turma_string.lower()

    return turma_string.replace("turma:", "").strip()[:20]


def _codigos_escola(codigo_escola: str):
    """'ENTIDADE|ESCOLA' → (entidade, escola); sem '|' a escola é '1' (mesma regra do serializer)."""
    try:
        cod_entidade, cod_escola = codigo_escola.split("|")
    except ValueError:
        cod_entidade, cod_escola = codigo_escola, "1"
    return str(cod_entidade), str(cod_escola)


def importar_da_api(buscar, serializer_class, model):
    """
    Busca todas as páginas da API externa, valida e substitui o conteúdo da tabela.

    Tudo ou nada: a tabela é esvaziada e recarregada na mesma transação.
    Se uma página falhar ou algum registro for inválido, os dados atuais são mantidos.
    """
    try:
        data = buscar()
    except ExternalApiError as e:
        return Response({"error": str(e)}, status=status.HTTP_502_BAD_GATEWAY)

    if not data or "result" not in data:
        return Response({"error": "Não foi possível obter dados da API"}, status=status.HTTP_400_BAD_REQUEST)

    items = data["result"]
    if not items:
        # Proteção: não apaga a tabela se a API responder vazio (ex.: instabilidade)
        return Response(
            {"error": "A API não retornou registros; os dados atuais foram mantidos."},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    serializer = serializer_class(data=items, many=True)
    if not serializer.is_valid():
        erros = [
            {"registro": indice, "erros": erro}
            for indice, erro in enumerate(serializer.errors, start=1)
            if erro
        ]
        return Response(
            {
                "error": f"{len(erros)} registro(s) inválido(s); nada foi importado.",
                "erros": erros[:MAX_ERROS_RETORNADOS],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    with transaction.atomic():
        apagados, _ = model.objects.all().delete()
        criados = model.objects.bulk_create(
            [model(**valores) for valores in serializer.validated_data],
            batch_size=IMPORT_BATCH_SIZE,
        )

    resposta = {
        "paginas": data.get("totalPages"),
        "total_registros_api": data.get("totalRecords"),
        "total_recebidos": len(items),
        "registros_apagados": apagados,
        "total_importados": len(criados),
    }
    nao_obtidos = data.get("nao_obtidos") or []
    if nao_obtidos:
        # Registros que a API externa não devolveu nem buscando um a um
        resposta["total_nao_obtidos"] = len(nao_obtidos)
        resposta["nao_obtidos"] = nao_obtidos[:MAX_ERROS_RETORNADOS]
        resposta["paginas_com_falha"] = data.get("paginas_com_falha")
    return Response(resposta, status=status.HTTP_201_CREATED)


def importar_responsaveis_com_boletos_staging(status_cobranca: int):
    """
    Busca TODAS as páginas de responsaveis-com-boletos?StatusCobranca=<status>
    (mesma paginação do importar-boletosApi) e grava no staging
    (ResponsavelImportacao + BoletoImportacao + TelefoneImportacao).

    Não apaga o staging antes (use "Limpar Importação"): assim os status 1 e 2 se somam.
    Tudo ou nada: registro inválido ou entidade/escola não cadastrada → nada é gravado.
    """
    try:
        data = importar_responsaveis_com_boletos(status_cobranca)
    except ExternalApiError as e:
        return Response({"error": str(e)}, status=status.HTTP_502_BAD_GATEWAY)

    items = data["result"]

    serializer = ResponsavelImportacaoSerializer(data=items, many=True)
    if not serializer.is_valid():
        erros = [
            {"registro": indice, "cpf": (items[indice - 1] or {}).get("cpf"), "erros": erro}
            for indice, erro in enumerate(serializer.errors, start=1)
            if erro
        ]
        return Response(
            {
                "error": f"{len(erros)} registro(s) inválido(s); nada foi importado.",
                "erros": erros[:MAX_ERROS_RETORNADOS],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Entidades e escolas em 2 consultas (o serializer.save() fazia ~3 INSERTs por responsável)
    chaves = {_codigos_escola(r["codigo_escola"]) for r in serializer.validated_data}
    entidades = {str(e.codigo): e for e in Entidade.objects.filter(codigo__in={c[0] for c in chaves})}
    escolas = {
        (str(e.entidade.codigo), str(e.codigo)): e
        for e in Escola.objects.select_related("entidade").filter(entidade__in=entidades.values())
    }
    faltando = sorted(f"{ent}|{esc}" for ent, esc in chaves if (ent, esc) not in escolas)
    if faltando:
        return Response(
            {
                "error": f"{len(faltando)} entidade/escola não cadastrada(s); nada foi importado.",
                "nao_cadastradas": faltando[:MAX_ERROS_RETORNADOS],
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    responsaveis, boletos, telefones = [], [], []
    for valores in serializer.validated_data:
        valores = dict(valores)
        boletos_data = valores.pop("boletos", [])
        telefones_data = valores.pop("telefones", [])
        responsavel = ResponsavelImportacao(**valores)  # o UUID é gerado aqui, antes do INSERT
        escola = escolas[_codigos_escola(responsavel.codigo_escola)]
        responsaveis.append(responsavel)
        boletos.extend(BoletoImportacao(responsavel=responsavel, escola=escola, **b) for b in boletos_data)
        telefones.extend(TelefoneImportacao(responsavel=responsavel, **t) for t in telefones_data)

    with transaction.atomic():
        ResponsavelImportacao.objects.bulk_create(responsaveis, batch_size=IMPORT_BATCH_SIZE)
        BoletoImportacao.objects.bulk_create(boletos, batch_size=IMPORT_BATCH_SIZE)
        TelefoneImportacao.objects.bulk_create(telefones, batch_size=IMPORT_BATCH_SIZE)

    resposta = {
        "status_cobranca": status_cobranca,
        "paginas": data.get("totalPages"),
        "total_registros_api": data.get("totalRecords"),
        "total_recebidos": len(items),
        "total_importados": len(responsaveis),
        "boletos_importados": len(boletos),
        "telefones_importados": len(telefones),
    }
    nao_obtidos = data.get("nao_obtidos") or []
    if nao_obtidos:
        resposta["total_nao_obtidos"] = len(nao_obtidos)
        resposta["nao_obtidos"] = nao_obtidos[:MAX_ERROS_RETORNADOS]
        resposta["paginas_com_falha"] = data.get("paginas_com_falha")
    return Response(resposta, status=status.HTTP_200_OK)


@transaction.atomic
def limpar_importacao_staging():
    boletos, _ = BoletoImportacao.objects.all().delete()
    telefones, _ = TelefoneImportacao.objects.all().delete()
    responsaveis, _ = ResponsavelImportacao.objects.all().delete()
    return {
        "boletos_apagados": boletos,
        "telefones_apagados": telefones,
        "responsaveis_apagados": responsaveis,
    }


def validar_responsaveis_staging():
    importados = ResponsavelImportacao.objects.all()

    criados = 0
    atualizados = 0
    erros = 0

    entidades = {entidade.codigo: entidade for entidade in Entidade.objects.all()}

    for item in importados.iterator():
        if not item.cpf:
            continue

        try:
            codigo = item.codigo_escola[:6]
            entidade = entidades.get(codigo)

            obj, created = Responsavel.objects.update_or_create(
                cpf=item.cpf,
                entidade=entidade,
                defaults={
                    "nome": item.nome,
                    "endereco": item.endereco,
                    "bairro": item.bairro,
                    "cidade": item.cidade,
                    "uf": item.uf,
                    "cep": item.cep,
                    "rg": item.rg,
                    "email": item.email,
                },
            )

            if created:
                criados += 1
            else:
                atualizados += 1

        except Exception as e:
            erros += 1
            print(f"Erro no CPF {item.cpf}: {e}")

    return {
        "criados": criados,
        "atualizados": atualizados,
        "erros": erros,
    }


def validar_boletos_staging():
    importados = BoletoImportacao.objects.select_related("responsavel").all()

    criados = 0
    atualizados = 0
    erros = 0

    tipo_cobranca = TipoCobranca.objects.get(id=1)
    entidades = {e.codigo: e for e in Entidade.objects.all()}
    responsaveis = {(r.entidade_id, r.cpf): r for r in Responsavel.objects.all()}
    dividas = {d.codigoCobranca: d for d in Divida.objects.all()}
    hoje = timezone.localdate()

    for item in importados:
        if not item.numero_carne:
            continue

        try:
            entidade_codigo = item.responsavel.codigo_escola[:6]
            entidade = entidades.get(entidade_codigo)

            if not entidade:
                raise Exception(f"Entidade não encontrada: {entidade_codigo}")

            responsavel = responsaveis.get((entidade.id, item.responsavel.cpf))

            if not responsavel:
                raise Exception(
                    f"Responsável não encontrado: {item.responsavel.cpf} (entidade {entidade_codigo})"
                )

            divida = dividas.get(item.codigo_carne)

            if divida:
                divida.dataUltimaImportacao = hoje
                divida.numeroCobranca = item.numero_carne
                divida.responsavel = responsavel
                divida.tipoCobranca = tipo_cobranca
                divida.dataVencimento = item.data_vencimento
                divida.valorCobranca = item.valor
                divida.valorMulta = item.multa
                divida.codigoAluno = item.codigo_aluno
                divida.percentualMulta = item.percentual_multa
                divida.percentualJuros = item.percentual_juro
                divida.serie = item.serie_turma
                divida.nomeAluno = item.aluno_nome
                divida.entidade = entidade
                divida.escola_id = item.escola_id

                divida.save()
                atualizados += 1
            else:
                nova = Divida.objects.create(
                    dataPrimeiraImportacao=hoje,
                    dataUltimaImportacao=hoje,
                    codigoCobranca=item.codigo_carne,
                    numeroCobranca=item.numero_carne,
                    responsavel=responsavel,
                    tipoCobranca=tipo_cobranca,
                    dataVencimento=item.data_vencimento,
                    valorCobranca=item.valor,
                    valorMulta=item.multa,
                    codigoAluno=item.codigo_aluno,
                    percentualMulta=item.percentual_multa,
                    percentualJuros=item.percentual_juro,
                    serie=item.serie_turma,
                    nomeAluno=item.aluno_nome,
                    entidade=entidade,
                    escola=item.escola,
                )

                dividas[item.codigo_carne] = nova
                criados += 1

        except Exception as e:
            erros += 1
            print(f"Erro no Codigo {item.codigo_carne}: {e}")

    return {
        "criados": criados,
        "atualizados": atualizados,
        "erros": erros,
    }


def importar_csv_arquivo(file):
    decoded = io.TextIOWrapper(file.file, encoding="utf-8")
    reader = csv.reader(decoded, delimiter=";")
    next(reader, None)

    erros = []
    responsaveis_sucesso = 0
    dividas_sucesso = 0
    novos_responsaveis = {}
    novas_dividas = []

    entidade = Entidade.objects.get(codigo="123456")  # Codigo do Grupo Objetivo

    escolas_cache = {e.codigo: e for e in Escola.objects.filter(entidade=entidade)}
    rows = list(reader)
    cpfs = {limpar_cpf(row[IDX_CPF]) for row in rows if row[IDX_CPF]}

    with transaction.atomic():
        for i, row in enumerate(rows, start=1):
            try:
                cpf = limpar_cpf(row[IDX_CPF])
                if not cpf:
                    raise ValueError("CPF vazio")

                obj = Responsavel(
                    nome=row[IDX_NOME].strip(),
                    cpf=limpar_cpf(row[IDX_CPF]).strip(),
                    rg=row[IDX_RG].strip(),
                    endereco=row[IDX_ENDERECO].strip(),
                    complemento=row[IDX_NUMERO_CASA].strip(),
                    bairro=row[IDX_BAIRRO].strip(),
                    cidade=row[IDX_CIDADE].strip(),
                    uf=row[IDX_UF].strip(),
                    cep=row[IDX_CEP].strip(),
                    telefones=row[IDX_TELEFONES].strip(),
                    entidade=entidade,
                )

                key = (entidade.id, cpf)
                novos_responsaveis[key] = obj
                responsaveis_sucesso += 1
            except Exception as e:
                erros.append({"linha": i, "erro": str(e)})

        Responsavel.objects.bulk_create(
            novos_responsaveis.values(),
            update_conflicts=True,
            unique_fields=["entidade", "cpf"],
            update_fields=[
                "nome",
                "rg",
                "endereco",
                "complemento",
                "bairro",
                "cidade",
                "uf",
                "cep",
                "telefones",
            ],
            batch_size=1000,
        )

        responsaveis_cache = {
            r.cpf: r for r in Responsavel.objects.filter(entidade=entidade, cpf__in=cpfs)
        }

        for i, row in enumerate(rows, start=1):
            try:
                cpf = limpar_cpf(row[IDX_CPF])
                responsavel = responsaveis_cache.get(cpf)
                if not responsavel:
                    raise ValueError(f"Responsável não encontrado: {cpf}")

                escola = escolas_cache.get(row[IDX_ESCOLA])
                if not escola:
                    raise ValueError(f"Escola não encontrada: {row[IDX_ESCOLA]}")

                numero_cobranca = row[IDX_NUMERO_COBRANCA].strip()
                if not numero_cobranca:
                    raise ValueError("Número da cobrança vazio")

                data_vencimento = formatar_data(row[IDX_DATA_VENCIMENTO])

                obj = Divida(
                    entidade=entidade,
                    responsavel=responsavel,
                    responsavelAtual=responsavel,
                    tipoCobranca_id=1,
                    numeroCobranca=numero_cobranca,
                    dataVencimento=data_vencimento,
                    valorCobrancaAcao=formatar_valor(row[IDX_VALOR_ACAO]),
                    valorCobranca=formatar_valor(row[IDX_VALOR]),
                    escola=escola,
                    nomeAluno=row[IDX_NOME_ALUNO].strip(),
                    codigoAluno=row[IDX_CODIGO_ALUNO].strip(),
                    serie=formata_serie(row[IDX_SERIE]).strip(),
                    ano=data_vencimento.year,
                )

                novas_dividas.append(obj)
                dividas_sucesso += 1
            except Exception as e:
                erros.append({"linha": i, "erro": str(e)})

        Divida.objects.bulk_create(
            novas_dividas,
            update_conflicts=True,
            unique_fields=["numeroCobranca", "entidade"],
            update_fields=[
                "responsavel",
                "responsavelAtual",
                "tipoCobranca",
                "dataVencimento",
                "valorCobrancaAcao",
                "valorCobranca",
                "escola",
                "nomeAluno",
                "codigoAluno",
                "serie",
            ],
            batch_size=1000,
        )

    return {
        "responsaveis-importados": responsaveis_sucesso,
        "dividas-importadas": dividas_sucesso,
        "erros": erros,
    }
