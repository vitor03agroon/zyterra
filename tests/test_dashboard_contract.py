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

    def test_dashboard_version_was_updated(self):
        self.assertIn("VERSÃO 1.0.1", DASHBOARD)


if __name__ == "__main__":
    unittest.main()
