import datetime
from decimal import Decimal
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from cobranca.models import (
    Acordo,
    AcordoParcela,
    Baixa,
    Banco,
    Divida,
    Entidade,
    Escola,
    Escritorio,
    Indice,
    PosicaoCheque,
    Responsavel,
    TemplateCarta,
    TipoCobranca,
    Usuario,
)


class SecurityAndBusinessRulesTests(APITestCase):
    def setUp(self):
        self.escritorio_a = Escritorio.objects.create(nome="Escritório A")
        self.escritorio_b = Escritorio.objects.create(nome="Escritório B")

        self.user_a = Usuario.objects.create_user(
            username="user_a",
            password="password123",
            escritorio=self.escritorio_a,
        )
        self.user_b = Usuario.objects.create_user(
            username="user_b",
            password="password123",
            escritorio=self.escritorio_b,
        )
        self.superuser = Usuario.objects.create_superuser(
            username="admin",
            password="password123",
            email="admin@example.com",
            escritorio=self.escritorio_a,
        )

        self.tipo = TipoCobranca.objects.create(id=1, nome="Boleto")
        self.banco = Banco.objects.create(id=1, nome="Banco Teste")

        self.entidade_a = Entidade.objects.create(
            codigo="000001", nome="Entidade A", escritorio=self.escritorio_a
        )
        self.entidade_b = Entidade.objects.create(
            codigo="000002", nome="Entidade B", escritorio=self.escritorio_b
        )

        self.escola_a = Escola.objects.create(
            codigo="1", nome="Escola A", entidade=self.entidade_a
        )
        self.escola_b = Escola.objects.create(
            codigo="1", nome="Escola B", entidade=self.entidade_b
        )

        self.resp_a = Responsavel.objects.create(
            cpf="11111111111", nome="Resp A", entidade=self.entidade_a
        )
        self.resp_b = Responsavel.objects.create(
            cpf="22222222222", nome="Resp B", entidade=self.entidade_b
        )

        self.posicao_b = PosicaoCheque.objects.create(
            nome="Posição B", escritorio=self.escritorio_b
        )

        self.acordo_b = Acordo.objects.create(
            responsavel=self.resp_b,
            data=datetime.date(2026, 1, 10),
            valor=Decimal("100.00"),
        )
        self.parcela_b = AcordoParcela.objects.create(
            acordo=self.acordo_b,
            vencimento=datetime.date(2026, 2, 10),
            valor=Decimal("100.00"),
        )

        self.divida_a = Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=self.resp_a,
            tipoCobranca=self.tipo,
            numeroCobranca="DIV-A-1",
            dataVencimento=datetime.date(2025, 1, 10),
            valorCobranca=Decimal("100.00"),
            escola=self.escola_a,
        )
        self.divida_b = Divida.objects.create(
            entidade=self.entidade_b,
            responsavel=self.resp_b,
            tipoCobranca=self.tipo,
            numeroCobranca="DIV-B-1",
            dataVencimento=datetime.date(2025, 1, 10),
            valorCobranca=Decimal("100.00"),
            escola=self.escola_b,
            acordo=self.acordo_b,
        )

    def test_posicao_cheque_isolated_on_write(self):
        self.client.force_authenticate(user=self.user_a)
        url = reverse("cobranca:posicaocheques-detail", args=[self.posicao_b.id])

        resp_put = self.client.put(url, {"nome": "Alterado"}, format="json")
        self.assertEqual(resp_put.status_code, status.HTTP_404_NOT_FOUND)

        resp_del = self.client.delete(url)
        self.assertEqual(resp_del.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(PosicaoCheque.objects.filter(id=self.posicao_b.id).exists())

    def test_acordo_parcela_isolated_by_escritorio(self):
        self.client.force_authenticate(user=self.user_a)
        url = reverse("cobranca:acordoparcelas-list")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["count"], 0)

        detail_url = reverse("cobranca:acordoparcelas-detail", args=[self.parcela_b.id])
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_404_NOT_FOUND)

    def test_superuser_permissions_on_admin_endpoints(self):
        # Usuário comum: leitura permitida em banco, escrita negada
        self.client.force_authenticate(user=self.user_a)
        self.assertEqual(
            self.client.get(reverse("cobranca:bancos-list")).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(
                reverse("cobranca:bancos-list"), {"id": 2, "nome": "Banco Novo"}, format="json"
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        # Endpoints restritos a superusuário
        self.assertEqual(
            self.client.get(reverse("cobranca:escritorios-list")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(reverse("cobranca:limpar-importacao")).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(reverse("cobranca:enviar-cobrancas-email")).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Superusuário: acesso liberado
        self.client.force_authenticate(user=self.superuser)
        self.assertEqual(
            self.client.get(reverse("cobranca:escritorios-list")).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(
                reverse("cobranca:bancos-list"), {"id": 2, "nome": "Banco Novo"}, format="json"
            ).status_code,
            status.HTTP_201_CREATED,
        )

    def test_pdf_endpoints_require_auth_and_respect_escritorio(self):
        extrato_url = reverse("cobranca:extrato", args=[self.resp_b.id])
        carta_url = reverse("cobranca:carta", args=[self.resp_b.id])
        entidade_url = reverse("cobranca:carta-por-entidade", args=[self.entidade_b.id])
        escola_url = reverse("cobranca:carta-por-escola", args=[self.escola_b.id])

        # Sem login -> 401
        for url in (extrato_url, carta_url, entidade_url, escola_url):
            self.assertEqual(self.client.get(url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Usuário de outro escritório -> 404
        self.client.force_authenticate(user=self.user_a)
        for url in (extrato_url, carta_url, entidade_url, escola_url):
            self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    def test_baixar_parcela_respects_escritorio_and_prevents_duplicates(self):
        url = reverse("cobranca:baixar-parcela")

        # Outro escritório não pode baixar parcela_b
        self.client.force_authenticate(user=self.user_a)
        resp_forbidden = self.client.post(url, {"parcela_id": str(self.parcela_b.id)}, format="json")
        self.assertEqual(resp_forbidden.status_code, status.HTTP_404_NOT_FOUND)

        # Escritório correto consegue baixar uma vez, mas não duas
        self.client.force_authenticate(user=self.user_b)
        with patch("cobranca.services.enviar_baixa_api", return_value={"ok": True}) as mock_api:
            first = self.client.post(url, {"parcela_id": str(self.parcela_b.id)}, format="json")
            self.assertEqual(first.status_code, status.HTTP_200_OK)
            self.assertEqual(Baixa.objects.filter(parcela=self.parcela_b).count(), 1)
            self.assertEqual(mock_api.call_count, 1)

            second = self.client.post(url, {"parcela_id": str(self.parcela_b.id)}, format="json")
            self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(Baixa.objects.filter(parcela=self.parcela_b).count(), 1)
            self.assertEqual(mock_api.call_count, 1)

    def test_calculado_isolated_and_handles_missing_indice(self):
        self.client.force_authenticate(user=self.user_a)

        # Responsável de outro escritório não sofre recálculo
        url_b = f"/api/dividas/{self.resp_b.id}/calculado/10/"
        resp_b = self.client.post(url_b)
        self.assertEqual(resp_b.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_b.data, [])
        self.divida_b.refresh_from_db()
        self.assertIsNone(self.divida_b.valorTotal)

        # Sem índice inicial -> 400 (não ZeroDivisionError)
        url_a = f"/api/dividas/{self.resp_a.id}/calculado/10/"
        resp_missing = self.client.post(url_a)
        self.assertEqual(resp_missing.status_code, status.HTTP_400_BAD_REQUEST)

        # Com índice cadastrado -> 200
        Indice.objects.create(ano=2025, mes=1, indice=Decimal("1.00000000"))
        resp_ok = self.client.post(url_a)
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(len(resp_ok.data), 1)

    def test_pdf_and_word_handle_empty_and_incomplete_dividas(self):
        resp_vazio = Responsavel.objects.create(
            cpf="33333333333", nome="Resp Sem Divida", entidade=self.entidade_a
        )
        self.client.force_authenticate(user=self.user_a)

        # Sem dívidas -> 404 limpo (em vez de IndexError 500)
        for route in ("cobranca:extrato", "cobranca:carta", "cobranca:carta-word"):
            res = self.client.get(reverse(route, args=[resp_vazio.id]))
            self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

        # Dívida sem escola e sem cálculo -> 200 sem erro
        resp_incompleto = Responsavel.objects.create(
            cpf="44444444444", nome="Resp Incompleto", entidade=self.entidade_a
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=resp_incompleto,
            tipoCobranca=self.tipo,
            numeroCobranca="DIV-INC-1",
            dataVencimento=datetime.date(2025, 3, 15),
            valorCobranca=Decimal("150.00"),
            escola=None,
        )

        for route, arg in (
            ("cobranca:extrato", resp_incompleto.id),
            ("cobranca:carta", resp_incompleto.id),
            ("cobranca:carta-word", resp_incompleto.id),
            ("cobranca:carta-por-entidade", self.entidade_a.id),
            ("cobranca:carta-entidade-word", self.entidade_a.id),
        ):
            res = self.client.get(reverse(route, args=[arg]))
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"Falhou em {route}")
            self.assertGreater(len(res.content), 0)

    @override_settings(
        STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        }
    )
    def test_admin_search_fields_work(self):
        self.client.force_login(self.superuser)
        for path in (
            "/admin/cobranca/responsavel/?q=Entidade",
            "/admin/cobranca/divida/?q=Entidade",
        ):
            res = self.client.get(path)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"Falhou em {path}")

    def test_extrato_sem_honorarios_auth_isolation_and_content(self):
        url_b = reverse("cobranca:extrato-sem-honorarios", args=[self.resp_b.id])
        # Sem login -> 401
        self.assertEqual(self.client.get(url_b).status_code, status.HTTP_401_UNAUTHORIZED)

        # Outro escritório -> 404
        self.client.force_authenticate(user=self.user_a)
        self.assertEqual(self.client.get(url_b).status_code, status.HTTP_404_NOT_FOUND)

        # Responsável sem dívidas -> 404
        resp_vazio = Responsavel.objects.create(
            cpf="55555555555", nome="Sem Divida", entidade=self.entidade_a
        )
        self.assertEqual(
            self.client.get(reverse("cobranca:extrato-sem-honorarios", args=[resp_vazio.id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Dívida calculada (com honorários preenchidos) -> 200 PDF
        self.divida_a.dataAcertoJw = datetime.date(2026, 12, 31)
        self.divida_a.anoInicioCorrecao = 2025
        self.divida_a.indiceInicial = Decimal("1.0000000000")
        self.divida_a.valorCorrigido = Decimal("110.00")
        self.divida_a.percentualMulta = Decimal("2.000000")
        self.divida_a.valorMultaJw = Decimal("2.00")
        self.divida_a.percentualJuros = Decimal("1.000000")
        self.divida_a.valorJuroJw = Decimal("10.00")
        self.divida_a.valorSubtotal = Decimal("122.00")
        self.divida_a.percentualHonorarios = Decimal("10.000000")
        self.divida_a.valorHonorarios = Decimal("12.20")
        self.divida_a.valorTotal = Decimal("134.20")
        self.divida_a.save()

        res_calc = self.client.get(
            reverse("cobranca:extrato-sem-honorarios", args=[self.resp_a.id])
        )
        self.assertEqual(res_calc.status_code, status.HTTP_200_OK)
        self.assertEqual(res_calc["Content-Type"], "application/pdf")
        self.assertTrue(res_calc.content.startswith(b"%PDF"))

        # Dívida incompleta (sem escola e sem cálculo) -> 200 PDF
        resp_inc = Responsavel.objects.create(
            cpf="66666666666", nome="Incompleto & Filho", entidade=self.entidade_a
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=resp_inc,
            tipoCobranca=self.tipo,
            numeroCobranca="DIV-SEM-HON-1",
            dataVencimento=datetime.date(2025, 5, 10),
            valorCobranca=Decimal("200.00"),
            escola=None,
        )
        res_inc = self.client.get(
            reverse("cobranca:extrato-sem-honorarios", args=[resp_inc.id])
        )
        self.assertEqual(res_inc.status_code, status.HTTP_200_OK)
        self.assertTrue(res_inc.content.startswith(b"%PDF"))

    def test_valor_acao_property_serializer_calc_baixa_acordo_and_pdfs(self):
        # 1) Property valor_efetivo
        self.assertEqual(self.divida_a.valor_efetivo, Decimal("100.00"))
        self.divida_a.statusValorAcao = True
        self.divida_a.valorCobrancaAcao = None
        self.assertEqual(self.divida_a.valor_efetivo, Decimal("100.00"))
        self.divida_a.valorCobrancaAcao = Decimal("500.00")
        self.assertEqual(self.divida_a.valor_efetivo, Decimal("500.00"))
        self.divida_a.save()

        # 2) Validação no serializer: statusValorAcao=True sem valorCobrancaAcao -> 400
        self.client.force_authenticate(user=self.user_a)
        detail_url = reverse("cobranca:dividas-detail", args=[self.divida_a.id])
        bad_patch = self.client.patch(
            detail_url,
            {"statusValorAcao": True, "valorCobrancaAcao": None},
            format="json",
        )
        self.assertEqual(bad_patch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("valorCobrancaAcao", bad_patch.data)

        # 3) Calculado usa valorCobrancaAcao (500.00 -> corrigido 1000.00, multa 2% = 10.00)
        Indice.objects.create(ano=2025, mes=1, indice=Decimal("1.00000000"))
        Indice.objects.create(ano=2026, mes=12, indice=Decimal("2.00000000"))
        resp_calc = self.client.post(f"/api/dividas/{self.resp_a.id}/calculado/10/")
        self.assertEqual(resp_calc.status_code, status.HTTP_200_OK)
        self.divida_a.refresh_from_db()
        self.assertEqual(self.divida_a.valorCorrigido, Decimal("1000.00"))
        self.assertEqual(self.divida_a.valorMultaJw, Decimal("10.00"))

        # 4) Baixa de parcela respeita o saldo de valorCobrancaAcao (60.00 em vez de 100.00)
        self.divida_b.valorCobrancaAcao = Decimal("60.00")
        self.divida_b.statusValorAcao = True
        self.divida_b.save()
        self.client.force_authenticate(user=self.user_b)
        with patch("cobranca.services.enviar_baixa_api", return_value={"ok": True}):
            resp_baixa = self.client.post(
                reverse("cobranca:baixar-parcela"),
                {"parcela_id": str(self.parcela_b.id)},
                format="json",
            )
        self.assertEqual(resp_baixa.status_code, status.HTTP_200_OK)
        baixa = Baixa.objects.get(parcela=self.parcela_b)
        self.assertEqual(baixa.valor, Decimal("60.00"))

        # 5) Acordo detalhe retorna valorCobrancaAcao e statusValorAcao
        acordo_detalhe_url = reverse("cobranca:acordos-detalhe", args=[self.acordo_b.id])
        resp_detalhe = self.client.get(acordo_detalhe_url)
        self.assertEqual(resp_detalhe.status_code, status.HTTP_200_OK)
        divida_json = resp_detalhe.data["dividas"][0]
        self.assertEqual(divida_json["statusValorAcao"], True)
        self.assertEqual(Decimal(str(divida_json["valorCobrancaAcao"])), Decimal("60.00"))

        # 6) Extratos PDF (com e sem honorários) funcionam com statusValorAcao=True
        self.client.force_authenticate(user=self.user_a)
        for route in ("cobranca:extrato", "cobranca:extrato-sem-honorarios"):
            pdf_res = self.client.get(reverse(route, args=[self.resp_a.id]))
            self.assertEqual(pdf_res.status_code, status.HTTP_200_OK)
            self.assertTrue(pdf_res.content.startswith(b"%PDF"))

    def test_dividas_ordering_and_document_exclusions(self):
        self.client.force_authenticate(user=self.user_a)

        # Ordenação: nomeAluno asc (nulls last), dataVencimento asc
        Divida.objects.filter(entidade=self.entidade_a).delete()
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=self.resp_a,
            tipoCobranca=self.tipo,
            numeroCobranca="ORD-NULL",
            dataVencimento=datetime.date(2024, 1, 1),
            valorCobranca=Decimal("50.00"),
            nomeAluno=None,
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=self.resp_a,
            tipoCobranca=self.tipo,
            numeroCobranca="ORD-B",
            dataVencimento=datetime.date(2025, 1, 1),
            valorCobranca=Decimal("50.00"),
            nomeAluno="Bruno",
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=self.resp_a,
            tipoCobranca=self.tipo,
            numeroCobranca="ORD-A2",
            dataVencimento=datetime.date(2025, 6, 1),
            valorCobranca=Decimal("50.00"),
            nomeAluno="Ana",
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=self.resp_a,
            tipoCobranca=self.tipo,
            numeroCobranca="ORD-A1",
            dataVencimento=datetime.date(2025, 2, 1),
            valorCobranca=Decimal("50.00"),
            nomeAluno="Ana",
        )

        list_res = self.client.get(reverse("cobranca:dividas-list"))
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        numeros = [item["numeroCobranca"] for item in list_res.data["results"]]
        self.assertEqual(numeros, ["ORD-A1", "ORD-A2", "ORD-B", "ORD-NULL"])

        # Flags que excluem tanto de extrato quanto de carta
        for idx, flag in enumerate(
            ("statusAcordo", "statusCancelado", "statusPagoJw", "statusEstornado"),
            start=1,
        ):
            resp_flag = Responsavel.objects.create(
                cpf=f"7{idx:010d}", nome=f"Resp {flag}", entidade=self.entidade_a
            )
            escola_flag = Escola.objects.create(
                codigo=f"F{idx}", nome=f"Escola {flag}", entidade=self.entidade_a
            )
            Divida.objects.create(
                entidade=self.entidade_a,
                responsavel=resp_flag,
                tipoCobranca=self.tipo,
                numeroCobranca=f"FLG-{idx}",
                dataVencimento=datetime.date(2025, 3, 1),
                valorCobranca=Decimal("100.00"),
                escola=escola_flag,
                **{flag: True},
            )
            for route, arg in (
                ("cobranca:extrato", resp_flag.id),
                ("cobranca:extrato-sem-honorarios", resp_flag.id),
                ("cobranca:carta", resp_flag.id),
                ("cobranca:carta-word", resp_flag.id),
                ("cobranca:carta-por-escola", escola_flag.id),
                ("cobranca:carta-escola-word", escola_flag.id),
            ):
                res = self.client.get(reverse(route, args=[arg]))
                self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND, f"{flag} falhou em {route}")

        # statusNaoEnviarCarta exclui das cartas, mas MANTÉM nos extratos
        resp_nocarta = Responsavel.objects.create(
            cpf="88888888888", nome="Resp Nao Carta", entidade=self.entidade_a
        )
        escola_nocarta = Escola.objects.create(
            codigo="NC1", nome="Escola Nao Carta", entidade=self.entidade_a
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=resp_nocarta,
            tipoCobranca=self.tipo,
            numeroCobranca="FLG-NOCARTA",
            dataVencimento=datetime.date(2025, 3, 1),
            valorCobranca=Decimal("100.00"),
            escola=escola_nocarta,
            statusNaoEnviarCarta=True,
        )
        for route in ("cobranca:extrato", "cobranca:extrato-sem-honorarios"):
            self.assertEqual(
                self.client.get(reverse(route, args=[resp_nocarta.id])).status_code,
                status.HTTP_200_OK,
            )
        for route, arg in (
            ("cobranca:carta", resp_nocarta.id),
            ("cobranca:carta-word", resp_nocarta.id),
            ("cobranca:carta-por-escola", escola_nocarta.id),
            ("cobranca:carta-escola-word", escola_nocarta.id),
        ):
            self.assertEqual(
                self.client.get(reverse(route, args=[arg])).status_code,
                status.HTTP_404_NOT_FOUND,
            )

        # valorPago > 0 exclui de extratos e cartas; valorPago == 0 mantém
        resp_pago = Responsavel.objects.create(
            cpf="99999999991", nome="Resp Pago", entidade=self.entidade_a
        )
        escola_pago = Escola.objects.create(
            codigo="PG1", nome="Escola Pago", entidade=self.entidade_a
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=resp_pago,
            tipoCobranca=self.tipo,
            numeroCobranca="FLG-PAGO-GT0",
            dataVencimento=datetime.date(2025, 3, 1),
            valorCobranca=Decimal("100.00"),
            valorPago=Decimal("0.01"),
            escola=escola_pago,
        )
        for route, arg in (
            ("cobranca:extrato", resp_pago.id),
            ("cobranca:extrato-sem-honorarios", resp_pago.id),
            ("cobranca:carta", resp_pago.id),
            ("cobranca:carta-word", resp_pago.id),
            ("cobranca:carta-por-escola", escola_pago.id),
            ("cobranca:carta-escola-word", escola_pago.id),
        ):
            self.assertEqual(
                self.client.get(reverse(route, args=[arg])).status_code,
                status.HTTP_404_NOT_FOUND,
                f"valorPago > 0 falhou em {route}",
            )

        resp_zero = Responsavel.objects.create(
            cpf="99999999992", nome="Resp Zero", entidade=self.entidade_a
        )
        escola_zero = Escola.objects.create(
            codigo="PG0", nome="Escola Zero", entidade=self.entidade_a
        )
        Divida.objects.create(
            entidade=self.entidade_a,
            responsavel=resp_zero,
            tipoCobranca=self.tipo,
            numeroCobranca="FLG-PAGO-0",
            dataVencimento=datetime.date(2025, 3, 1),
            valorCobranca=Decimal("100.00"),
            valorPago=Decimal("0.00"),
            escola=escola_zero,
        )
        for route, arg in (
            ("cobranca:extrato", resp_zero.id),
            ("cobranca:extrato-sem-honorarios", resp_zero.id),
            ("cobranca:carta", resp_zero.id),
            ("cobranca:carta-word", resp_zero.id),
            ("cobranca:carta-por-escola", escola_zero.id),
            ("cobranca:carta-escola-word", escola_zero.id),
        ):
            self.assertEqual(
                self.client.get(reverse(route, args=[arg])).status_code,
                status.HTTP_200_OK,
                f"valorPago == 0 falhou em {route}",
            )

        # Filtro ?so_devedores=true mantém apenas devedores (e quem tem só statusNaoEnviarCarta)
        so_dev_res = self.client.get(reverse("cobranca:dividas-list"), {"so_devedores": "true"})
        self.assertEqual(so_dev_res.status_code, status.HTTP_200_OK)
        numeros_dev = {item["numeroCobranca"] for item in so_dev_res.data["results"]}
        self.assertIn("ORD-A1", numeros_dev)
        self.assertIn("FLG-NOCARTA", numeros_dev)
        self.assertIn("FLG-PAGO-0", numeros_dev)
        self.assertNotIn("FLG-PAGO-GT0", numeros_dev)
        for idx in range(1, 5):
            self.assertNotIn(f"FLG-{idx}", numeros_dev)

    def test_template_carta_crud_isolation_and_rendering(self):
        from io import BytesIO
        from docx import Document

        self.client.force_authenticate(user=self.user_a)
        list_url = reverse("cobranca:templates-carta-list")

        # Cria template para escritório A
        create_res = self.client.post(
            list_url,
            {
                "nome": "1º Aviso Amigável",
                "texto": "Olá {{responsavel_nome}}, aluno {{aluno_nome}}.\n\nBoletos: {{boletos}}.",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        template_a_id = create_res.data["id"]

        # Template criado no escritório B não aparece nem pode ser acessado pelo A
        template_b = TemplateCarta.objects.create(
            nome="Template B", texto="Texto B", escritorio=self.escritorio_b
        )
        items_a = self.client.get(list_url).data["results"]
        self.assertEqual([i["id"] for i in items_a], [template_a_id])
        self.assertEqual(
            self.client.get(reverse("cobranca:templates-carta-detail", args=[template_b.id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Carta PDF e Word com template A
        self.divida_a.nomeAluno = "Lucas Teste"
        self.divida_a.save()

        pdf_res = self.client.get(
            reverse("cobranca:carta", args=[self.resp_a.id]),
            {"template_id": template_a_id},
        )
        self.assertEqual(pdf_res.status_code, status.HTTP_200_OK)
        self.assertTrue(pdf_res.content.startswith(b"%PDF"))

        docx_res = self.client.get(
            reverse("cobranca:carta-word", args=[self.resp_a.id]),
            {"template_id": template_a_id},
        )
        self.assertEqual(docx_res.status_code, status.HTTP_200_OK)
        doc = Document(BytesIO(docx_res.content))
        texto_gerado = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Olá Resp A, aluno Lucas Teste.", texto_gerado)
        self.assertIn("Boletos: DIV-A-1.", texto_gerado)

        # Template de outro escritório -> 404
        res_other = self.client.get(
            reverse("cobranca:carta", args=[self.resp_a.id]),
            {"template_id": str(template_b.id)},
        )
        self.assertEqual(res_other.status_code, status.HTTP_404_NOT_FOUND)

        # Sem template_id continua funcionando com texto padrão
        res_default = self.client.get(reverse("cobranca:carta", args=[self.resp_a.id]))
        self.assertEqual(res_default.status_code, status.HTTP_200_OK)
        self.assertTrue(res_default.content.startswith(b"%PDF"))

    def test_buscar_todas_paginas_sequencial_com_delay(self):
        from cobranca import services

        respostas = {
            0: {"result": [{"id": 1}], "currentPage": 0, "totalPages": 3, "totalRecords": 3, "totalItemByPage": 1},
            1: {"result": [{"id": 2}], "currentPage": 1, "totalPages": 3, "totalRecords": 3, "totalItemByPage": 1},
            2: {"result": [{"id": 3}], "currentPage": 2, "totalPages": 3, "totalRecords": 3, "totalItemByPage": 1},
        }
        chamadas = []

        def fake_get(url, params):
            chamadas.append(params["PageIndex"])
            return respostas[params["PageIndex"]], None

        with (
            patch.object(services, "EXTERNAL_MAX_WORKERS", 1),
            patch.object(services, "EXTERNAL_PAGE_DELAY", 0.35),
            patch.object(services, "_get_page_detalhado", side_effect=fake_get),
            patch("cobranca.services.time.sleep") as mock_sleep,
        ):
            dados = services.buscar_todas_paginas("https://exemplo.local/api", page_size=1)

        self.assertEqual(chamadas, [0, 1, 2])
        self.assertEqual(mock_sleep.call_count, 2)
        mock_sleep.assert_called_with(0.35)
        self.assertEqual(dados["result"], [{"id": 1}, {"id": 2}, {"id": 3}])
        self.assertEqual(dados["totalPages"], 3)
        self.assertEqual(dados["totalRecords"], 3)
        self.assertEqual(dados["nao_obtidos"], [])
