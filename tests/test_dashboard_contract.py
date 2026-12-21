from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = (ROOT / "static" / "index.html").read_text(encoding="utf-8")


class DashboardContractTests(unittest.TestCase):
    def test_primary_metric_uses_production_records(self):
        self.assertIn("Registros de produção", DASHBOARD)
        self.assertIn('data.registros_producao||0', DASHBOARD)
        self.assertNotIn("Registros de análises", DASHBOARD)
        self.assertNotIn("analises_integradas", DASHBOARD)

    def test_global_search_does_not_route_solo_to_finance(self):
        self.assertNotIn('term.includes("solo")', DASHBOARD)
        self.assertNotIn('term.includes("an")', DASHBOARD)
        self.assertIn('term.includes("finance")', DASHBOARD)
        self.assertIn('term.includes("simulador")', DASHBOARD)

    def test_operational_intelligence_is_in_workspace_navigation(self):
        self.assertIn('href="/inteligencia-operacional"', DASHBOARD)
        self.assertIn(">Inteligência Operacional", DASHBOARD)
        dairy = (ROOT / "static" / "pecuaria.html").read_text(encoding="utf-8")
        self.assertNotIn('href="/inteligencia-operacional"', dairy)

    def test_dashboard_version_was_updated(self):
        self.assertIn("VERSÃO 1.5.0", DASHBOARD)


if __name__ == "__main__":
    unittest.main()


class ProductionCalendarContractTests(unittest.TestCase):
    def test_calendar_keeps_individual_and_collective_separate(self):
        page = (ROOT / "static" / "pecuaria.html").read_text(encoding="utf-8")
        self.assertIn('"Não consolidado"', page)
        self.assertIn('totals.individual', page)
        self.assertIn('totals.coletiva', page)
        self.assertNotIn('const total=Object.values(map).reduce((a,b)=>a+b,0)', page)


class HerdCompletenessContractTests(unittest.TestCase):
    def test_completeness_endpoint_is_read_only_and_farm_scoped(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        start = source.index('@app.get("/api/pecuaria/leite/cadastro/completude")')
        end = source.index('@app.post("/api/pecuaria/leite/animais/{animal_id}/ficha")', start)
        endpoint = source[start:end]
        self.assertIn("validar_acesso_leite(usuario, fazenda_id, db)", endpoint)
        self.assertIn("AnimalLeite.fazenda_id == fazenda_id", endpoint)
        self.assertIn("FichaAnimalLeite.fazenda_id == fazenda_id", endpoint)
        self.assertNotIn("db.commit()", endpoint)
        self.assertIn('"percentual_completo"', endpoint)
        self.assertIn('"faltantes"', endpoint)

    def test_pecuaria_displays_completeness_and_direct_edit_action(self):
        page = (ROOT / "static" / "pecuaria.html").read_text(encoding="utf-8")
        self.assertIn("Completude cadastral do rebanho", page)
        self.assertIn("/api/pecuaria/leite/cadastro/completude", page)
        self.assertIn("Salvar fichas selecionadas", page)
        self.assertIn("/api/pecuaria/leite/animais/fichas/lote", page)

    def test_dashboard_version_is_1_2_0(self):
        dashboard = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn("VERSÃO 1.5.0", dashboard)


class OperationalIntelligenceContractTests(unittest.TestCase):
    def test_operational_module_is_routed_and_linked(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        page = (ROOT / "static" / "inteligencia_operacional.html").read_text(encoding="utf-8")
        self.assertIn('@app.get("/inteligencia-operacional"', source)
        for tool, href in (
            ("Eficiência alimentar", "/static/eficiencia-alimentar.html"),
            ("Rotação de pastagens", "/static/rotacao-pastagens.html"),
            ("Manutenção", "/static/manutencao.html"),
            ("Equipe", "/static/equipe.html"),
            ("Contratos", "/static/contratos.html"),
        ):
            self.assertIn(tool, page)
            self.assertIn(href, page)

    def test_each_operational_tool_has_its_own_page_and_calculation(self):
        pages = {
            "eficiencia-alimentar.html": "calcFeed",
            "rotacao-pastagens.html": "calcPasture",
            "manutencao.html": "calcMachine",
            "equipe.html": "calcTeam",
            "contratos.html": "calcContract",
        }
        for filename, calculation in pages.items():
            page = (ROOT / "static" / filename).read_text(encoding="utf-8")
            self.assertIn(calculation, page)
            self.assertIn("Inteligência operacional", page)
            self.assertIn("valueAsNumber", page)

