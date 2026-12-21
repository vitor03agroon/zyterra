from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

class InlineJavaScriptTests(unittest.TestCase):
    def test_inline_scripts_parse(self):
        pages = [
            "static/index.html",
            "static/pecuaria.html",
            "static/gestao-rural.html",
            "static/diario-operacional.html",
        ]
        for relative in pages:
            source = (ROOT / relative).read_text(encoding="utf-8")
            scripts = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script\s*>", source, re.I | re.S)
            for index, script in enumerate(scripts):
                if not script.strip():
                    continue
                with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8") as handle:
                    handle.write(script)
                    handle.flush()
                    result = subprocess.run(
                        ["node", "--check", handle.name],
                        capture_output=True, text=True, check=False
                    )
                self.assertEqual(
                    result.returncode, 0,
                    f"Invalid inline JavaScript in {relative}, script {index + 1}:\n{result.stderr}"
                )

if __name__ == "__main__":
    unittest.main()
