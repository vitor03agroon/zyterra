from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "main.py").read_text(encoding="utf-8")
MODELS = (ROOT / "database" / "models_rural.py").read_text(encoding="utf-8")
EXTENDED = (ROOT / "database" / "models_rural_extended.py").read_text(encoding="utf-8")
WORKSPACE = (ROOT / "static" / "gestao-rural.html").read_text(encoding="utf-8")
DIARY = (ROOT / "static" / "diario-operacional.html").read_text(encoding="utf-8")
PECUARIA = (ROOT / "static" / "pecuaria.html").read_text(encoding="utf-8")

class RuralPackageContractTests(unittest.TestCase):
    def test_models_are_loaded_before_schema_creation(self):
        self.assertLess(MAIN.index("from database.models_rural import"), MAIN.index("Base.metadata.create_all(bind"))
        for model in ("DietaLote", "Piquete", "AtivoRural", "TurnoEquipe", "ContratoRural",
                      "MedicamentoLote", "AplicacaoSanitaria", "CotacaoCompra", "CustoRecria",
                      "RegraRecorrenciaFinanceira", "FechamentoFinanceiro", "ConciliacaoFinanceira"):
            self.assertIn("class " + model + "(", MODELS)
        for model in ("ItemEstoqueRural", "MovimentoEstoqueRural", "CotacaoComparativa", "ReferenciaReposicao", "ProtocoloSanitario", "AnexoOcorrenciaCampo", "TurnoEquipeVinculado"):
            self.assertIn("class " + model + "(", EXTENDED)
        self.assertIn("unidade_util = Column(String(40), nullable=False)", EXTENDED)
        self.assertIn("volume_litros = Column(Numeric(12,2), nullable=False, default=0)", EXTENDED)
        self.assertIn("class LancamentoBancoHoras(", EXTENDED)
        self.assertIn("class RecorrenciaFinanceiraExecucao(", MODELS)
        self.assertIn("RecorrenciaFinanceiraExecucao", MAIN)

    def test_all_rural_tables_create_on_clean_sqlite(self):
        from sqlalchemy import create_engine, inspect
        from database.database import Base
        import database.models  # noqa: F401
        import database.models_rural  # noqa: F401
        import database.models_rural_extended  # noqa: F401

        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=engine)
        tables = set(inspect(engine).get_table_names())
        for table in (
            "dietas_lote", "piquetes", "ativos_rurais", "turnos_equipe_vinculados",
            "lancamentos_banco_horas", "recorrencias_financeiras_execucoes",
            "itens_estoque_rural", "movimentos_estoque_rural",
        ):
            self.assertIn(table, tables)
        engine.dispose()

    def test_new_endpoints_are_farm_scoped(self):
        for route in ("/api/gestao/dietas", "/api/gestao/iofc", "/api/gestao/piquetes",
                      "/api/gestao/ativos", "/api/gestao/turnos", "/api/gestao/contratos",
                      "/api/gestao/sanidade/medicamentos", "/api/gestao/sanidade/aplicacoes",
                      "/api/gestao/compras/cotacoes", "/api/gestao/recria/custos",
                      "/api/financeiro/leite/recorrencias", "/api/pecuaria/leite/ranking-inteligente",
                      "/api/simulador/meta-reversa", "/api/simulador/comparar-cenarios",
                      "/api/gestao/estoque", "/api/gestao/compras/cotacoes-normalizadas",
                      "/api/gestao/recria/comparativo", "/api/gestao/sanidade/protocolos",
                      "/api/gestao/equipe/turnos-vinculados", "/api/gestao/equipe/banco-horas", "/api/simulador/manter-vs-substituir",
                      "/api/dashboard/variacoes-executivas", "/api/pecuaria/leite/animais/fichas/lote",
                      "/api/pecuaria/leite/producao/sugestoes-assistidas",
                      "/api/operacional/ocorrencias/{ocorrencia_id}/anexos",
                      "/api/gestao/equipe/colaboradores",
                      "/api/gestao/compras/cotacoes-normalizadas/{cotacao_id}/previsao-financeira",
                      "/api/simulador/cenarios-automaticos"):
            self.assertIn(route, MAIN)

    def test_legacy_turno_endpoint_uses_existing_schema_fields(self):
        start = MAIN.index('@app.post("/api/gestao/turnos")')
        end = MAIN.index('@app.get("/api/gestao/turnos")', start)
        endpoint = MAIN[start:end]
        self.assertIn("dia=_date(d.data_turno)", endpoint)
        self.assertNotIn("d.volume_litros", endpoint)
        self.assertIn("data_turno=dia", endpoint)

    def test_sanitary_withdrawal_is_flagged_on_individual_milk_entry(self):
        start = MAIN.index('@app.post("/api/pecuaria/leite/producao")')
        end = MAIN.index('@app.', start + 10)
        endpoint = MAIN[start:end]
        self.assertIn("leite_descartado", endpoint)
        self.assertIn("AplicacaoSanitaria.carencia_ate >= dia", endpoint)
        self.assertIn("carencia_ate", endpoint)

    def test_bank_hours_api_is_scoped_and_exposed_in_workspace(self):
        self.assertIn('@app.post("/api/gestao/equipe/banco-horas")', MAIN)
        self.assertIn('@app.get("/api/gestao/equipe/banco-horas")', MAIN)
        self.assertIn('@app.get("/api/financeiro/leite/conciliacoes/pendentes")', MAIN)
        self.assertIn("LancamentoBancoHoras.fazenda_id==fazenda_id", MAIN)
        self.assertIn("ConciliacaoFinanceira.fazenda_id==fazenda_id", MAIN)
        self.assertIn("with_for_update()", MAIN)
        self.assertIn("loadPendingReconciliations", WORKSPACE)
        self.assertIn('@app.get("/api/gestao/animais")', MAIN)
        self.assertIn('@app.get("/api/gestao/sanidade/medicamentos")', MAIN)
        self.assertIn('fillSelect("dLote"', WORKSPACE)
        self.assertIn('fillSelect("eItemId"', WORKSPACE)
        self.assertIn('fillSelect("sMedicamentoId"', WORKSPACE)
        self.assertNotIn('id="dLote" type="number"', WORKSPACE)
        self.assertIn("saveBankHours", WORKSPACE)
        self.assertIn("loadBankHours", WORKSPACE)

    def test_assisted_milking_defaults_to_local_date_and_warns_on_withdrawal(self):
        self.assertIn('if(!$("data").value)$("data").value=localDate(new Date())', DIARY)
        self.assertIn("result.leite_descartado", DIARY)
        self.assertIn("DESCARTADO por carência sanitária", DIARY)
        self.assertIn("result.leite_descartado", PECUARIA)
        self.assertIn('"desvio_relevante":desvio_relevante', MAIN)
        self.assertIn('x.status==="ja_lancado"?"disabled":""', DIARY)

    def test_dashboard_decomposition_uses_one_available_production_basis(self):
        self.assertIn('base_volume=atual_c,anterior_c,"coletiva"', MAIN)
        self.assertIn('base_volume=atual_i,anterior_i,"individual"', MAIN)
        self.assertIn('"efeito_volume":round(volume_factor,2) if volume_factor is not None else None', MAIN)
        self.assertIn("preco_comparavel=bool", MAIN)
        self.assertIn("janelas compartilham competência", MAIN)
        self.assertIn('"amostras_atual":len(precos)', MAIN)

    def test_reconciliation_accepts_signed_statement_values(self):
        self.assertIn("abs(abs(float(m.valor))-abs(valor_extrato))", MAIN)

    def test_financial_period_lock_is_applied_to_legacy_crud(self):
        self.assertIn("def exigir_competencia_aberta", MAIN)
        for route in ('@app.post("/api/financeiro/leite/movimentacoes")',
                      '@app.put("/api/financeiro/leite/movimentacoes/{movimentacao_id}")',
                      '@app.delete("/api/financeiro/leite/movimentacoes/{movimentacao_id}")'):
            start = MAIN.index(route)
            next_route = MAIN.find("@app.", start + len(route))
            endpoint = MAIN[start: next_route if next_route > 0 else len(MAIN)]
            self.assertIn("exigir_competencia_aberta", endpoint)

    def test_ui_uses_authenticated_persistent_api(self):
        self.assertIn('Authorization":"Bearer "+token()', WORKSPACE)
        self.assertIn("/api/gestao/iofc", WORKSPACE)
        self.assertIn("/api/financeiro/leite/fechamentos/", WORKSPACE)
        self.assertIn("/api/gestao/estoque", WORKSPACE)
        self.assertIn("/api/gestao/equipe/banco-horas", WORKSPACE)
        self.assertIn("saveBankHours", WORKSPACE)
        self.assertIn("loadBankHours", WORKSPACE)
        self.assertIn("const localDate=", WORKSPACE)
        self.assertNotIn("new Date().toISOString().slice(0,10)", WORKSPACE)
        self.assertIn("/api/gestao/compras/cotacoes-normalizadas", WORKSPACE)
        self.assertIn("/api/simulador/manter-vs-substituir", WORKSPACE)
        self.assertNotIn("localStorage", WORKSPACE)

    def test_dashboard_exposes_integrated_workspace(self):
        dashboard = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/gestao-rural"', dashboard)
        self.assertIn("VERSÃO 1.5.0", dashboard)

class RuralEndpointIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("DATABASE_URL", "sqlite:///./zyterra-test.db")
        os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret")
        import main
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from database.database import Base

        cls.main = main
        cls.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(bind=cls.engine)
        cls.Session = sessionmaker(bind=cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        from datetime import date
        self.date = date
        self.db = self.Session()

    def tearDown(self):
        self.db.close()

    def test_shift_overlap_is_date_aware_across_midnight(self):
        from datetime import date
        day = date(2026, 12, 20)
        overlaps = self.main.turnos_se_sobrepoem
        self.assertFalse(overlaps(day, "02:00", "08:00", day, "22:00", "06:00"))
        self.assertTrue(overlaps(date(2026, 12, 21), "02:00", "08:00", day, "22:00", "06:00"))
        self.assertTrue(overlaps(day, "22:00", "06:00", date(2026, 12, 21), "02:00", "08:00"))
        self.assertTrue(overlaps(day, "08:00", "12:00", day, "11:00", "15:00"))

    def test_iofc_attributes_production_to_the_lot_active_on_each_date(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from database.models import AnimalLeite, LoteRebanho, AnimalLoteEvento, ProducaoLeite, PrecoLeiteRecebido
        from database.models_rural import DietaLote

        animal = AnimalLeite(fazenda_id=1, numero=1, situacao="em_lactacao", ativo=1)
        lote_a = LoteRebanho(fazenda_id=1, nome="Lote A", ativo=1)
        lote_b = LoteRebanho(fazenda_id=1, nome="Lote B", ativo=1)
        self.db.add_all([animal, lote_a, lote_b])
        self.db.flush()
        self.db.add_all([
            AnimalLoteEvento(fazenda_id=1, animal_id=animal.id, lote_id=lote_a.id,
                             data_entrada=self.date(2026, 12, 1), data_saida=self.date(2026, 12, 10),
                             registrado_por=1),
            AnimalLoteEvento(fazenda_id=1, animal_id=animal.id, lote_id=lote_b.id,
                             data_entrada=self.date(2026, 12, 11), data_saida=None, registrado_por=1),
            DietaLote(fazenda_id=1, lote_id=lote_a.id, ingrediente="Dieta A",
                      quantidade_kg_dia=5, custo_kg=2, animais=1, sobra_kg_dia=0,
                      vigencia_inicio=self.date(2026, 12, 1), registrado_por=1),
            DietaLote(fazenda_id=1, lote_id=lote_b.id, ingrediente="Dieta B",
                      quantidade_kg_dia=5, custo_kg=2, animais=1, sobra_kg_dia=0,
                      vigencia_inicio=self.date(2026, 12, 1), registrado_por=1),
            ProducaoLeite(fazenda_id=1, animal_id=animal.id, tipo_coleta="individual",
                          data_producao=self.date(2026, 12, 5), sessao="manha", litros=7, registrado_por=1),
            ProducaoLeite(fazenda_id=1, animal_id=animal.id, tipo_coleta="individual",
                          data_producao=self.date(2026, 12, 20), sessao="manha", litros=9, registrado_por=1),
            PrecoLeiteRecebido(fazenda_id=1, competencia=self.date(2026, 12, 1),
                               preco_litro=2.5, volume_litros=16, registrado_por=1),
        ])
        self.db.commit()
        with patch.object(self.main, "validar_acesso_leite"):
            result = self.main.diagnostico_iofc(
                1, "2026-12-01", "2026-12-31", SimpleNamespace(id=1), self.db
            )
        por_nome = {x["lote"]: x["litros_individuais_registrados"] for x in result["lotes"]}
        self.assertEqual(por_nome["Lote A"], 7.0)
        self.assertEqual(por_nome["Lote B"], 9.0)

    def test_reconciliation_rejects_nonfinite_values_and_closed_periods(self):
        from datetime import date, datetime
        from types import SimpleNamespace
        from unittest.mock import patch
        from fastapi import HTTPException
        from database.models import MovimentacaoFinanceiraLeite
        from database.models_rural import FechamentoFinanceiro

        movement = MovimentacaoFinanceiraLeite(
            fazenda_id=1, tipo="despesa", categoria="Teste", descricao="Despesa teste",
            valor=100, data_movimento=date(2026, 12, 20), status="realizado", registrado_por=1
        )
        self.db.add(movement)
        self.db.flush()
        self.db.add(FechamentoFinanceiro(
            fazenda_id=1, competencia="2026-12", status="fechado",
            fechado_por=1, fechado_em=datetime(2026, 12, 20)
        ))
        self.db.commit()
        with patch.object(self.main, "validar_acesso_leite"):
            with self.assertRaises(HTTPException) as invalid:
                self.main.conciliar_movimentacao(
                    movement.id, "2026-12-20", float("nan"), None, 1, SimpleNamespace(id=1), self.db
                )
            self.assertEqual(invalid.exception.status_code, 400)
            with self.assertRaises(HTTPException) as closed:
                self.main.conciliar_movimentacao(
                    movement.id, "2026-12-20", 100, None, 1, SimpleNamespace(id=1), self.db
                )
            self.assertEqual(closed.exception.status_code, 423)

    def test_stock_rejects_negative_balance_and_allows_zero_adjustment(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from fastapi import HTTPException
        from database.models_rural_extended import ItemEstoqueRural

        item = ItemEstoqueRural(
            fazenda_id=1, nome="Ração teste", categoria="Alimentação",
            unidade="kg", saldo_atual=5, estoque_minimo=0, consumo_medio_diario=0
        )
        self.db.add(item)
        self.db.commit()
        with patch.object(self.main, "validar_acesso_leite"):
            with self.assertRaises(HTTPException) as raised:
                self.main.movimentar_estoque(
                    item.id,
                    self.main.EstoqueMovimentoIn(tipo="saida", quantidade=6, data_movimento="2026-12-20"),
                    1, SimpleNamespace(id=1), self.db
                )
            self.assertEqual(raised.exception.status_code, 409)
            result = self.main.movimentar_estoque(
                item.id,
                self.main.EstoqueMovimentoIn(tipo="ajuste", quantidade=0, data_movimento="2026-12-20"),
                1, SimpleNamespace(id=1), self.db
            )
        self.assertEqual(result["saldo_atual"], 0)

    def test_rearing_comparison_only_includes_animals_in_selected_current_phase(self):
        from datetime import date
        from types import SimpleNamespace
        from unittest.mock import patch
        from database.models import AnimalLeite
        from database.models_rural import CustoRecria
        from database.models_rural_extended import ReferenciaReposicao

        ready = AnimalLeite(fazenda_id=1, numero=4, situacao="novilha", ativo=1)
        growing = AnimalLeite(fazenda_id=1, numero=5, situacao="novilha", ativo=1)
        self.db.add_all([ready, growing])
        self.db.flush()
        self.db.add_all([
            CustoRecria(fazenda_id=1, animal_id=ready.id, fase="Bezerra", categoria_custo="Nutrição",
                        descricao="Aleitamento", valor=100, data_custo=date(2026, 1, 1), registrado_por=1),
            CustoRecria(fazenda_id=1, animal_id=ready.id, fase="Novilha", categoria_custo="Nutrição",
                        descricao="Dieta", valor=500, data_custo=date(2026, 12, 1), registrado_por=1),
            CustoRecria(fazenda_id=1, animal_id=growing.id, fase="Bezerra", categoria_custo="Nutrição",
                        descricao="Aleitamento", valor=100, data_custo=date(2026, 1, 1), registrado_por=1),
            CustoRecria(fazenda_id=1, animal_id=growing.id, fase="Desmama", categoria_custo="Nutrição",
                        descricao="Dieta", valor=200, data_custo=date(2026, 6, 1), registrado_por=1),
            ReferenciaReposicao(fazenda_id=1, categoria="Novilha", valor_referencia=2000,
                                data_referencia=date(2026, 12, 1), fonte="Cotação teste", registrado_por=1),
        ])
        self.db.commit()
        with patch.object(self.main, "validar_acesso_leite"):
            result = self.main.comparar_recria_com_reposicao(
                1, "Novilha", SimpleNamespace(id=1), self.db
            )
        self.assertEqual(result["animais_com_custos_registrados"], 2)
        self.assertEqual(result["animais_na_fase_comparada"], 1)
        self.assertEqual(result["animais"][0]["animal_id"], ready.id)
        self.assertEqual(result["animais"][0]["custo_acumulado"], 600.0)

    def test_assisted_suggestion_keeps_already_launched_status_when_deviating(self):
        from datetime import date
        from types import SimpleNamespace
        from unittest.mock import patch
        from database.models import AnimalLeite, ProducaoLeite

        animal = AnimalLeite(fazenda_id=1, numero=3, situacao="em_lactacao", ativo=1)
        self.db.add(animal)
        self.db.flush()
        self.db.add_all([
            ProducaoLeite(fazenda_id=1, animal_id=animal.id, tipo_coleta="individual",
                          data_producao=date(2026, 12, 19), sessao="manha", litros=10, registrado_por=1),
            ProducaoLeite(fazenda_id=1, animal_id=animal.id, tipo_coleta="individual",
                          data_producao=date(2026, 12, 20), sessao="manha", litros=15, registrado_por=1),
        ])
        self.db.commit()
        with patch.object(self.main, "validar_acesso_leite"):
            result = self.main.sugestoes_assistidas(
                1, "2026-12-20", "manha", 25, SimpleNamespace(id=1), self.db
            )
        item = next(x for x in result["itens"] if x["animal_id"] == animal.id)
        self.assertEqual(item["status"], "ja_lancado")
        self.assertTrue(item["desvio_relevante"])

    def test_individual_production_during_milk_withdrawal_is_marked_discarded(self):
        from datetime import date
        from types import SimpleNamespace
        from unittest.mock import patch
        from database.models import AnimalLeite, ProducaoLeite
        from database.models_rural import AplicacaoSanitaria

        animal = AnimalLeite(fazenda_id=1, numero=2, situacao="em_lactacao", ativo=1)
        self.db.add(animal)
        self.db.flush()
        self.db.add(AplicacaoSanitaria(
            fazenda_id=1, animal_id=animal.id, medicamento_lote_id=1,
            diagnostico="Teste de carência", dose=1, unidade="dose", via="intramuscular",
            data_aplicacao=date(2026, 12, 18), carencia_ate=date(2026, 12, 22),
            registrado_por=1
        ))
        self.db.commit()
        dados = SimpleNamespace(
            tipo_coleta="individual", sessao="manha", litros=12,
            data_producao="2026-12-20", animal_id=animal.id, observacao=None
        )
        with patch.object(self.main, "validar_acesso_leite"), patch.object(self.main, "registrar_auditoria"):
            result = self.main.registrar_producao_leite(dados, 1, SimpleNamespace(id=1), self.db)
        saved = self.db.query(ProducaoLeite).filter(ProducaoLeite.animal_id == animal.id).one()
        self.assertTrue(result["leite_descartado"])
        self.assertEqual(result["carencia_ate"], "2026-12-22")
        self.assertIn("LEITE DESCARTADO", saved.observacao)


if __name__ == "__main__":
    unittest.main()
