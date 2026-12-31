import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.db import models, transaction
from rest_framework import serializers
from cobranca.models import (
    TipoCobranca,
    Banco,
    Escritorio,
    PosicaoCheque,
    Entidade,
    Escola,
    Responsavel,
    PosicaoContrato,
    Lugar,
    Andamento,
    Alinea,
    Acordo,
    AcordoParcela,
    ResponsavelApi,
    BoletoApi,
    Divida,
    TelefoneImportacao,
    BoletoImportacao,
    ResponsavelImportacao,
    Indice,
    Usuario,
    TemplateCarta,
)


class NestedPrimaryKeyRelatedField(serializers.PrimaryKeyRelatedField):
    def to_internal_value(self, data):
        # Se vier objeto {"id": "..."}
        if isinstance(data, dict):
            data = data.get("id")

        return super().to_internal_value(data)


class UsuarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Usuario
        fields = ["id", "username", "escritorio"]


class TipoCobrancaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TipoCobranca
        fields = "__all__"


class BancoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Banco
        fields = "__all__"


class EscritorioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Escritorio
        fields = "__all__"


class PosicaoChequeSerializer(serializers.ModelSerializer):
    class Meta:
        model = PosicaoCheque
        fields = "__all__"
        extra_kwargs = {"escritorio": {"read_only": True}}


class EntidadeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Entidade
        fields = "__all__"
        extra_kwargs = {"escritorio": {"read_only": True}}


class EscolaSerializer(serializers.ModelSerializer):
    entidade = NestedPrimaryKeyRelatedField(
        queryset=Entidade.objects.all()
    )

    class Meta:
        model = Escola
        fields = "__all__"

    def validate_entidade(self, value):
        request = self.context.get("request")
        if request is not None and value.escritorio_id != request.user.escritorio_id:
            raise serializers.ValidationError("A entidade não pertence ao seu escritório.")
        # Na alteração a entidade da escola não pode ser trocada
        if self.instance is not None and value.pk != self.instance.entidade_id:
            raise serializers.ValidationError("A entidade da escola não pode ser alterada.")
        return value


class EscolaListSerializer(EscolaSerializer):
    entidade = EntidadeSerializer(read_only=True)


class ResponsavelSerializer(serializers.ModelSerializer):
    entidade = NestedPrimaryKeyRelatedField(
        queryset=Entidade.objects.all()
    )

    class Meta:
        model = Responsavel
        fields = "__all__"
        validators = []

    def validate_cpf(self, value):
        return re.sub(r'\D', '', value)

    def validate_entidade(self, value):
        request = self.context.get("request")
        if request is not None and value.escritorio_id != request.user.escritorio_id:
            raise serializers.ValidationError("A entidade não pertence ao seu escritório.")
        # Na alteração a entidade do responsável não pode ser trocada
        if self.instance is not None and value.pk != self.instance.entidade_id:
            raise serializers.ValidationError("A entidade do responsável não pode ser alterada.")
        return value


class ResponsavelListSerializer(ResponsavelSerializer):
    entidade = EntidadeSerializer(read_only=True)


class PosicaoContratoSerializer(serializers.ModelSerializer):
    class Meta:
        model = PosicaoContrato
        fields = "__all__"
        extra_kwargs = {"escritorio": {"read_only": True}}


class LugarSerializer(serializers.ModelSerializer):
    class Meta:
        model = Lugar
        fields = "__all__"
        extra_kwargs = {"escritorio": {"read_only": True}}


class AndamentoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Andamento
        fields = "__all__"
        extra_kwargs = {"escritorio": {"read_only": True}}


class AlineaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Alinea
        fields = "__all__"


class AcordoParcelaSerializer(serializers.ModelSerializer):
    class Meta:
        model = AcordoParcela
        fields = ["id", "vencimento", "valor", "data_pagamento"]


class AcordoSerializer(serializers.ModelSerializer):
    parcelas = AcordoParcelaSerializer(
        source="acordo_parcelas",
        many=True,
        read_only=True,
    )
    dividas = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
    )
    # Campos somente leitura acrescentados para a listagem de acordos
    responsavel_nome = serializers.CharField(source="responsavel.nome", read_only=True)
    responsavel_cpf = serializers.CharField(source="responsavel.cpf", read_only=True)

    class Meta:
        model = Acordo
        fields = [
            "id",
            "responsavel",
            "responsavel_nome",
            "responsavel_cpf",
            "data",
            "valor",
            "parcelas",
            "dividas",
        ]


class AcordoParcelaCreateSerializer(serializers.Serializer):
    dataVencimento = serializers.DateField()
    # numeric(10, 2) no banco
    valor = serializers.DecimalField(max_digits=10, decimal_places=2)
    dataPagamento = serializers.DateField(required=False, allow_null=True)


class AcordoCreateSerializer(serializers.Serializer):
    responsavelId = serializers.PrimaryKeyRelatedField(
        queryset=Responsavel.objects.select_related("entidade")
    )
    data = serializers.DateField()
    # numeric(10, 2) no banco
    valorTotal = serializers.DecimalField(max_digits=10, decimal_places=2)
    parcelas = AcordoParcelaCreateSerializer(many=True)
    dividaIds = serializers.PrimaryKeyRelatedField(
        queryset=Divida.objects.select_related("entidade"),
        many=True,
    )


class AcordoDetalheParcelaSerializer(serializers.ModelSerializer):
    baixada = serializers.SerializerMethodField()

    class Meta:
        model = AcordoParcela
        fields = ["id", "vencimento", "valor", "data_pagamento", "baixada"]

    def get_baixada(self, obj):
        # .all() aproveita o prefetch_related("acordo_parcelas__baixas") da view
        return len(obj.baixas.all()) > 0


class AcordoDetalheDividaSerializer(serializers.ModelSerializer):
    entidade_nome = serializers.CharField(source="entidade.nome", read_only=True)
    responsavel_nome = serializers.CharField(source="responsavel.nome", read_only=True)

    class Meta:
        model = Divida
        fields = [
            "id",
            "entidade",
            "entidade_nome",
            "responsavel",
            "responsavel_nome",
            "numeroCobranca",
            "parcela",
            "dataVencimento",
            "valorCobranca",
            "valorCobrancaAcao",
            "statusValorAcao",
            "nomeAluno",
        ]


class AcordoDetalheSerializer(serializers.ModelSerializer):
    """Acordo completo para a tela de cadastro: responsável, parcelas e dívidas detalhadas."""

    responsavel_nome = serializers.CharField(source="responsavel.nome", read_only=True)
    responsavel_cpf = serializers.CharField(source="responsavel.cpf", read_only=True)
    entidade = serializers.UUIDField(source="responsavel.entidade_id", read_only=True)
    parcelas = AcordoDetalheParcelaSerializer(source="acordo_parcelas", many=True, read_only=True)
    dividas = AcordoDetalheDividaSerializer(many=True, read_only=True)
    tem_baixas = serializers.SerializerMethodField()

    class Meta:
        model = Acordo
        fields = [
            "id",
            "data",
            "valor",
            "entidade",
            "responsavel",
            "responsavel_nome",
            "responsavel_cpf",
            "parcelas",
            "dividas",
            "tem_baixas",
        ]

    def get_tem_baixas(self, obj):
        return any(len(p.baixas.all()) > 0 for p in obj.acordo_parcelas.all())


class DecimalArredondadoField(serializers.DecimalField):
    """
    Arredonda (meio para cima) para as casas decimais da coluna antes de validar.
    A API externa envia valores como 0.1500 ou 8.9800; sem isso o DRF recusa
    qualquer valor com mais casas do que o campo permite.
    """

    def to_internal_value(self, data):
        if data not in (None, "") and self.decimal_places is not None:
            try:
                data = Decimal(str(data)).quantize(
                    Decimal(1).scaleb(-self.decimal_places), rounding=ROUND_HALF_UP
                )
            except InvalidOperation:
                pass  # deixa o DRF devolver a mensagem de valor inválido
        return super().to_internal_value(data)


class BoletoSerializer(serializers.ModelSerializer):
    # Todos os DecimalField do model passam a arredondar em vez de recusar
    serializer_field_mapping = {
        **serializers.ModelSerializer.serializer_field_mapping,
        models.DecimalField: DecimalArredondadoField,
    }

    class Meta:
        model = BoletoApi
        fields = "__all__"


class DividaSerializer(serializers.ModelSerializer):
    entidade = NestedPrimaryKeyRelatedField(
        queryset=Entidade.objects.all()
    )
    responsavel = NestedPrimaryKeyRelatedField(
        queryset=Responsavel.objects.all()
    )
    responsavelAtual = NestedPrimaryKeyRelatedField(
        queryset=Responsavel.objects.all(),
        required = False,
        allow_null = True,
    )
    escola = NestedPrimaryKeyRelatedField(
        queryset=Escola.objects.all(),
        required=False,
        allow_null=True,
    )
    posicaoContrato = NestedPrimaryKeyRelatedField(
        queryset=PosicaoContrato.objects.all(),
        required=False,
        allow_null=True,
    )
    posicaoCheque = NestedPrimaryKeyRelatedField(
        queryset=PosicaoCheque.objects.all(),
        required=False,
        allow_null=True,
    )
    andamento = NestedPrimaryKeyRelatedField(
        queryset=Andamento.objects.all(),
        required=False,
        allow_null=True,
    )
    lugar = NestedPrimaryKeyRelatedField(
        queryset=Lugar.objects.all(),
        required=False,
        allow_null=True,
    )
    acordo = NestedPrimaryKeyRelatedField(
        queryset=Acordo.objects.all(),
        required=False,
        allow_null=True,
    )
    banco = NestedPrimaryKeyRelatedField(
        queryset=Banco.objects.all(),
        required=False,
        allow_null=True,
    )
    alinea = NestedPrimaryKeyRelatedField(
        queryset=Alinea.objects.all(),
        required=False,
        allow_null=True,
    )
    tipoCobranca = NestedPrimaryKeyRelatedField(
        queryset=TipoCobranca.objects.all()
    )
    alterado_por = NestedPrimaryKeyRelatedField(
        queryset=Usuario.objects.all(),
        required=False,
        allow_null=True,
    )

    # Aba "Observações" da tela de dívida: é a obs do RESPONSÁVEL da dívida (não da dívida).
    # Se vier no corpo, grava em responsavel.obs junto com a dívida.
    obsResponsavel = serializers.CharField(
        write_only=True, required=False, allow_null=True, allow_blank=True
    )

    class Meta:
        model = Divida
        fields = "__all__"
        validators = []

    def validate(self, attrs):
        request = self.context.get("request")
        if request is not None:
            escritorio_id = request.user.escritorio_id
            entidade = attrs.get("entidade")
            if entidade is not None and entidade.escritorio_id != escritorio_id:
                raise serializers.ValidationError(
                    {"entidade": "A entidade não pertence ao seu escritório."}
                )
            responsavel = attrs.get("responsavel")
            if responsavel is not None and responsavel.entidade.escritorio_id != escritorio_id:
                raise serializers.ValidationError(
                    {"responsavel": "O responsável não pertence ao seu escritório."}
                )

        status_valor_acao = attrs.get(
            "statusValorAcao",
            self.instance.statusValorAcao if self.instance else False,
        )
        valor_acao = attrs.get(
            "valorCobrancaAcao",
            self.instance.valorCobrancaAcao if self.instance else None,
        )
        if status_valor_acao and valor_acao is None:
            raise serializers.ValidationError(
                {"valorCobrancaAcao": "Informe o valor (ação) quando 'Valor ação' estiver marcado."}
            )
        return attrs

    def _salvar_obs_responsavel(self, divida, obs):
        responsavel = divida.responsavel
        responsavel.obs = obs or None
        responsavel.save(update_fields=["obs"])

    def create(self, validated_data):
        tem_obs = "obsResponsavel" in validated_data
        obs = validated_data.pop("obsResponsavel", None)
        with transaction.atomic():
            divida = super().create(validated_data)
            if tem_obs:
                self._salvar_obs_responsavel(divida, obs)
        return divida

    def update(self, instance, validated_data):
        tem_obs = "obsResponsavel" in validated_data
        obs = validated_data.pop("obsResponsavel", None)
        with transaction.atomic():
            divida = super().update(instance, validated_data)
            if tem_obs:
                self._salvar_obs_responsavel(divida, obs)
        return divida


class DividaListSerializer(DividaSerializer):
    # Leitura: obs do responsável da dívida
    obsResponsavel = serializers.CharField(source="responsavel.obs", read_only=True, allow_null=True)
    entidade = EntidadeSerializer(read_only=True)
    responsavel = ResponsavelSerializer(read_only=True)
    responsavelAtual = ResponsavelSerializer(read_only=True)
    escola = EscolaSerializer(read_only=True)
    posicaoContrato = PosicaoContratoSerializer(read_only=True)
    posicaoCheque = PosicaoChequeSerializer(read_only=True)
    andamento = AndamentoSerializer(read_only=True)
    lugar = LugarSerializer(read_only=True)
    acordo = AcordoSerializer(read_only=True)
    banco = BancoSerializer(read_only=True)
    alinea = AlineaSerializer(read_only=True)
    tipoCobranca = TipoCobrancaSerializer(read_only=True)
    alterado_por = UsuarioSerializer(read_only=True)


class TelefoneImportacaoSerializer(serializers.ModelSerializer):
    ePrincipal = serializers.BooleanField(source="e_principal")

    class Meta:
        model = TelefoneImportacao
        fields = [
            "numero",
            "descricao",
            "ePrincipal",
        ]


class BoletoImportacaoSerializer(serializers.ModelSerializer):
    codigoCarne = serializers.IntegerField(source="codigo_carne")
    codigoAluno = serializers.IntegerField(source="codigo_aluno")
    numeroCarne = serializers.CharField(source="numero_carne")
    dataVencimento = serializers.DateTimeField(source="data_vencimento")

    percentualMulta = serializers.DecimalField(
        max_digits=5, decimal_places=2, source="percentual_multa"
    )
    jurosDia = serializers.DecimalField(
        max_digits=10, decimal_places=4, source="juros_dia"
    )
    percentualJuro = serializers.DecimalField(
        max_digits=5, decimal_places=2, source="percentual_juro"
    )

    serieTurma = serializers.CharField(source="serie_turma")
    statusCobranca = serializers.IntegerField(source="status_cobranca")
    alunoNome = serializers.CharField(source="aluno_nome")
    alunoGenero = serializers.CharField(source="aluno_genero")
    alunoDataNascimento = serializers.DateTimeField(source="aluno_data_nascimento")

    class Meta:
        model = BoletoImportacao
        fields = [
            "codigoCarne",
            "codigoAluno",
            "numeroCarne",
            "dataVencimento",
            "valor",
            "multa",
            "percentualMulta",
            "jurosDia",
            "percentualJuro",
            "serieTurma",
            "statusCobranca",
            "alunoNome",
            "alunoGenero",
            "alunoDataNascimento",
        ]

class ResponsavelApiSerializer(serializers.ModelSerializer):
    def to_internal_value(self, data):
        """
        Normaliza os textos da API externa antes de validar:
        tira espaços, troca "" por null (as colunas aceitam null, não vazio)
        e corta no tamanho da coluna (ex.: rg com 20, uf com 2).
        """
        if isinstance(data, dict):
            data = dict(data)
            for nome in self.Meta.fields:
                valor = data.get(nome)
                if isinstance(valor, str):
                    valor = valor.strip()
                    max_length = ResponsavelApi._meta.get_field(nome).max_length
                    if max_length:
                        valor = valor[:max_length]
                    data[nome] = valor or None
        return super().to_internal_value(data)

    class Meta:
        model = ResponsavelApi
        fields = [
            "cpf",
            "nome",
            "rg",
            "endereco",
            "barrio",
            "cidade",
            "uf",
            "cep",
            "email",
            "nacionalidade",
        ]


class ResponsavelImportacaoSerializer(serializers.ModelSerializer):
    _entidades_cache = {}
    _escolas_cache = {}

    codigoEscola = serializers.CharField(source="codigo_escola")
    barrio = serializers.CharField(source="bairro")

    boletos = BoletoImportacaoSerializer(many=True)
    telefones = TelefoneImportacaoSerializer(many=True)

    class Meta:
        model = ResponsavelImportacao
        fields = [
            "codigoEscola",
            "cpf",
            "nome",
            "rg",
            "endereco",
            "barrio",
            "cidade",
            "uf",
            "cep",
            "email",
            "nacionalidade",
            "boletos",
            "telefones",
        ]
        # A API externa manda alguns responsáveis sem cidade/UF/CEP: aceita vazio
        extra_kwargs = {
            "cidade": {"allow_blank": True},
            "uf": {"allow_blank": True},
            "cep": {"allow_blank": True},
        }

    # Valores usados quando a API externa manda o campo vazio ("", só espaços ou null)
    PADROES_SE_VAZIO = {
        "cpf": "10000000000",
        "endereco": "não informado",
        "barrio": "não informado",
    }

    def to_internal_value(self, data):
        if isinstance(data, dict):
            data = dict(data)
            for campo, padrao in self.PADROES_SE_VAZIO.items():
                valor = data.get(campo)
                if valor is None or (isinstance(valor, str) and not valor.strip()):
                    data[campo] = padrao
        return super().to_internal_value(data)

    def create(self, validated_data):
        boletos_data = validated_data.pop("boletos", [])
        telefones_data = validated_data.pop("telefones", [])

        responsavel = ResponsavelImportacao.objects.create(**validated_data)

        try:
            cod_entidade, cod_escola = responsavel.codigo_escola.split("|")
        except ValueError:
            cod_entidade = responsavel.codigo_escola
            cod_escola = "1"

        if cod_entidade not in self._entidades_cache:
            self._entidades_cache[cod_entidade] = Entidade.objects.get(
                codigo=cod_entidade
            )

        entidade = self._entidades_cache[cod_entidade]

        escola_key = f"{cod_entidade}|{cod_escola}"

        if escola_key not in self._escolas_cache:
            self._escolas_cache[escola_key] = Escola.objects.get(
                entidade=entidade,
                codigo=cod_escola,
            )

        escola = self._escolas_cache[escola_key]

        boletos = [
            BoletoImportacao(
                responsavel=responsavel,
                escola=escola,
                **boleto,
            )
            for boleto in boletos_data
        ]

        BoletoImportacao.objects.bulk_create(
            boletos,
            batch_size=1000,
        )

        telefones = [
            TelefoneImportacao(
                responsavel=responsavel,
                **telefone,
            )
            for telefone in telefones_data
        ]

        TelefoneImportacao.objects.bulk_create(
            telefones,
            batch_size=1000,
        )

        return responsavel


class IndiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Indice
        fields = "__all__"


class TemplateCartaSerializer(serializers.ModelSerializer):
    class Meta:
        model = TemplateCarta
        fields = "__all__"
        extra_kwargs = {"escritorio": {"read_only": True}}
