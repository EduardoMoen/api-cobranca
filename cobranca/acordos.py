"""
Gravação de acordos: cabeçalho (Acordo), parcelas (AcordoParcela) e vínculo das dívidas (Divida.acordo).

Tudo é gravado em uma única transação: ou o acordo inteiro é salvo, ou nada é salvo.
"""
from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError

from cobranca.models import Acordo, AcordoParcela, Baixa, Divida


def acordo_tem_baixas(acordo: Acordo) -> bool:
    """Parcela com baixa já distribuiu valores nas dívidas e pode ter sido enviada à API externa."""
    return Baixa.objects.filter(parcela__acordo=acordo).exists()


def _validar(dados: dict, escritorio_id, acordo: Acordo | None) -> None:
    if not escritorio_id:
        raise PermissionDenied("Usuário não está vinculado a um escritório.")

    responsavel = dados["responsavelId"]
    if responsavel.entidade.escritorio_id != escritorio_id:
        raise ValidationError({"responsavelId": ["Responsável não pertence ao seu escritório."]})

    dividas = dados["dividaIds"]
    if len({d.id for d in dividas}) != len(dividas):
        raise ValidationError({"dividaIds": ["A mesma dívida foi informada mais de uma vez."]})

    fora_do_escritorio = [d.numeroCobranca for d in dividas if d.entidade.escritorio_id != escritorio_id]
    if fora_do_escritorio:
        raise ValidationError(
            {"dividaIds": [f"Dívidas fora do seu escritório: {', '.join(fora_do_escritorio)}."]}
        )

    em_outro_acordo = [
        d.numeroCobranca
        for d in dividas
        if d.acordo_id is not None and (acordo is None or d.acordo_id != acordo.id)
    ]
    if em_outro_acordo:
        raise ValidationError(
            {"dividaIds": [f"Dívidas já vinculadas a outro acordo: {', '.join(em_outro_acordo)}."]}
        )

    if dados["valorTotal"] <= 0:
        raise ValidationError({"valorTotal": ["O valor do acordo deve ser maior que zero."]})

    for i, parcela in enumerate(dados["parcelas"], start=1):
        if parcela["valor"] <= 0:
            raise ValidationError({"parcelas": [f"Parcela {i}: o valor deve ser maior que zero."]})


@transaction.atomic
def salvar_acordo(dados: dict, escritorio_id, acordo: Acordo | None = None) -> Acordo:
    """
    Cria (acordo=None) ou atualiza um acordo.

    dados: validated_data de AcordoCreateSerializer
      responsavelId, data, valorTotal, parcelas[{dataVencimento, valor, dataPagamento?}], dividaIds
    """
    if acordo is not None:
        # Trava o acordo para evitar duas gravações simultâneas
        acordo = Acordo.objects.select_for_update().get(pk=acordo.pk)
        if acordo_tem_baixas(acordo):
            raise ValidationError(
                {"non_field_errors": ["Acordo com parcelas baixadas não pode ser alterado."]}
            )

    _validar(dados, escritorio_id, acordo)

    if acordo is None:
        acordo = Acordo.objects.create(
            responsavel=dados["responsavelId"],
            data=dados["data"],
            valor=dados["valorTotal"],
        )
    else:
        acordo.responsavel = dados["responsavelId"]
        acordo.data = dados["data"]
        acordo.valor = dados["valorTotal"]
        acordo.save()
        # Sem baixas: as parcelas podem ser substituídas
        acordo.acordo_parcelas.all().delete()

    AcordoParcela.objects.bulk_create(
        [
            AcordoParcela(
                acordo=acordo,
                vencimento=parcela["dataVencimento"],
                valor=parcela["valor"],
                data_pagamento=parcela.get("dataPagamento"),
            )
            for parcela in dados["parcelas"]
        ]
    )

    ids = [d.id for d in dados["dividaIds"]]
    # Dívidas retiradas do acordo voltam a ficar livres
    Divida.objects.filter(acordo=acordo).exclude(id__in=ids).update(acordo=None)
    Divida.objects.filter(id__in=ids).update(acordo=acordo)

    return acordo


@transaction.atomic
def excluir_acordo(acordo: Acordo) -> None:
    """Desvincula as dívidas, apaga as parcelas e o acordo. Bloqueado se houver baixas."""
    acordo = Acordo.objects.select_for_update().get(pk=acordo.pk)
    if acordo_tem_baixas(acordo):
        raise ValidationError({"non_field_errors": ["Acordo com parcelas baixadas não pode ser excluído."]})

    Divida.objects.filter(acordo=acordo).update(acordo=None)
    acordo.acordo_parcelas.all().delete()
    acordo.delete()
