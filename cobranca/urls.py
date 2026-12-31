from django.urls import path
from rest_framework import routers
from cobranca.views import (
    BancoViewSet,
    TipoCobrancaViewSet,
    EscritorioViewSet,
    PosicaoChequeViewSet,
    EntidadeViewSet,
    ResponsavelViewSet,
    PosicaoContratoViewSet,
    LugarViewSet,
    AndamentoViewSet,
    AlineaViewSet,
    AcordoViewSet,
    AcordoParcelaViewSet,
    IndiceViewSet,
    ImportBoletosView,
    EscolaViewSet,
    DividaViewSet,
    extrato_sem_honorarios_view,
    extrato_view,
    ImportarResponsaveisComBoletos,
    ImportarResponsaveisComBoletos2,
    ImportResponsaveisApi,
    EnviarEmail,
    EnviarCobrancasEmail,
    carta_view,
    ValidarResponsaveis,
    ValidarBoletos,
    ImportCsvView,
    carta_por_entidade_view,
    carta_por_escola_view, carta_word_view, carta_por_escola_word_view, carta_por_entidade_word_view, CriarAcordo,
    BaixarParcela, PrimeiraParcelaNaoPagaView, AtualizarAcordo, LimparImportacao,
)

app_name = "cobranca"

router = routers.DefaultRouter()

router.register("tipocobrancas", TipoCobrancaViewSet, basename="tipocobrancas")
router.register("bancos", BancoViewSet, basename="bancos")
router.register("escritorios", EscritorioViewSet, basename="escritorios")
router.register("posicaocheques", PosicaoChequeViewSet, basename="posicaocheques"),
router.register("entidades", EntidadeViewSet, basename="entidades"),
router.register("escolas", EscolaViewSet, basename="escolas"),
router.register("responsaveis", ResponsavelViewSet, basename="responsaveis"),
router.register("posicaocontratos", PosicaoContratoViewSet, basename="posicaocontratos"),
router.register("lugares", LugarViewSet, basename="lugares"),
router.register("andamentos", AndamentoViewSet, basename="andamentos"),
router.register("alineas", AlineaViewSet, basename="alineas"),
router.register("acordos", AcordoViewSet, basename="acordos"),
router.register("acordoparcelas", AcordoParcelaViewSet, basename="acordoparcelas"),
router.register("dividas", DividaViewSet, basename="dividas"),
router.register("indices", IndiceViewSet, basename="indices"),

urlpatterns = router.urls + [
    path("importar-boletosApi/", ImportBoletosView.as_view(), name="importar-boletosApi"),
    path("importar-responsaveisApi/", ImportResponsaveisApi.as_view(), name="importar-responsaveisApi"),
    path("importar-responsaveis-com-boletos/", ImportarResponsaveisComBoletos.as_view(), name="import-resp"),
    path("importar-responsaveis-com-boletos-2/", ImportarResponsaveisComBoletos2.as_view(), name="import-resp-2"),
    path("mandar-email/", EnviarEmail.as_view(), name="enviar-email"),
    path("enviar-cobrancas-email/", EnviarCobrancasEmail.as_view(), name="enviar-cobrancas-email"),
    path("dividas/<uuid:responsavel_id>/extrato/", extrato_view, name="extrato"),
    path(
        "dividas/<uuid:responsavel_id>/extrato-sem-honorarios/",
        extrato_sem_honorarios_view,
        name="extrato-sem-honorarios",
    ),
    path("dividas/<uuid:responsavel_id>/carta/", carta_view, name="carta"),
    path("dividas/<uuid:responsavel_id>/carta-word/", carta_word_view, name="carta-word"),
    path("dividas/<uuid:escola_id>/carta-escola/", carta_por_escola_view, name="carta-por-escola"),
    path("dividas/<uuid:escola_id>/carta-escola-word/", carta_por_escola_word_view, name="carta-escola-word"),
    path("dividas/<uuid:entidade_id>/carta-entidade/", carta_por_entidade_view, name="carta-por-entidade"),
    path("dividas/<uuid:entidade_id>/carta-entidade-word/", carta_por_entidade_word_view, name="carta-entidade-word"),
    path("limpar-importacao/", LimparImportacao.as_view(), name="limpar-importacao"),
    path("validar-responsaveis/", ValidarResponsaveis.as_view(), name="validar-responsaveis"),
    path("validar-boletos/", ValidarBoletos.as_view(), name="validar-boletos"),
    path("importar-csv/", ImportCsvView.as_view(), name="importar-csv"),
    path("criar-acordo/", CriarAcordo.as_view(), name="criar-acordo"),
    path("atualizar-acordo/<uuid:acordo_id>/", AtualizarAcordo.as_view(), name="atualizar-acordo"),
    path("baixar-parcela/", BaixarParcela.as_view(), name="baixar-parcela"),
    path("primeira-nao-paga/<uuid:responsavel_id>/", PrimeiraParcelaNaoPagaView.as_view(), name="primeira-nao-paga"),
]
