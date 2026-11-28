"""Comprobar sintaxis de scripts embebidos sin cambiar el frontend existente."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class InterfazMultiparteTest(unittest.TestCase):
    def test_interfaz_y_api(self):
        html=(Path(__file__).resolve().parents[1]/'Vectorizador.html').read_text('utf-8')
        self.assertIn('multiBtn',html)
        self.assertIn('multiFilesInput',html)
        self.assertIn('/api/vectorizar-multiparte',html)
        from servidor import app
        self.assertIn('/api/vectorizar-multiparte',{r.path for r in app.routes})

    @unittest.skipUnless(shutil.which('node'),'Node.js no disponible')
    def test_sintaxis_javascript_embebido(self):
        html=(Path(__file__).resolve().parents[1]/'Vectorizador.html').read_text('utf-8')
        scripts=re.findall(r'<script(?:\\s[^>]*)?>([\\s\\S]*?)</script>',html)
        self.assertTrue(scripts)
        for js in scripts:
            if not js.strip():continue
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/'interfaz.js'
                p.write_text(js,'utf-8')
                result=subprocess.run(['node','--check',str(p)],capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':
    unittest.main()
