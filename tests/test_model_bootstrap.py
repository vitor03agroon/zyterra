from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ModelBootstrapTests(unittest.TestCase):
    def test_main_import_registers_all_tables_on_sqlite(self):
        with tempfile.TemporaryDirectory() as directory:
            env = os.environ.copy()
            env["DATABASE_URL"] = "sqlite:///" + str(Path(directory) / "bootstrap.db")
            env["JWT_SECRET_KEY"] = "test-only-secret-not-for-production"
            result = subprocess.run(
                [sys.executable, "-c", "import main; print(len(main.Base.metadata.tables))"],
                cwd=ROOT, env=env, capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.strip().isdigit())
            self.assertGreater(int(result.stdout.strip()), 20)

if __name__ == "__main__":
    unittest.main()
