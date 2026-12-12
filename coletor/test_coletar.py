"""Testes do coletor. Rodar com:  python -m unittest coletor/test_coletar.py"""
import json
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import coletar  # noqa: E402

TABELA = """
<div class="grouping"><h3>Rio Sapucaí</h3>
<table class="tbl">
  <thead><tr><th>Estação</th><th>Data/Hora</th><th>Valor (m)</th></tr></thead>
  <tbody>
    <tr><td>Ponte</td><td>12/12/2026 17:30</td><td>2,37</td></tr>
    <tr><td>Ponte</td><td>12/12/2026 17:15:00</td><td>2,35 m</td></tr>
    <tr><td>Ponte</td><td>12/12/2026 17h00</td><td>2.31</td></tr>
    <tr><td>Ponte</td><td>sem data</td><td>2,30</td></tr>
    <tr><td>Ponte</td><td>12/12/2026 16:45</td><td>999</td></tr>
  </tbody>
</table></div>
"""


class TestParser(unittest.TestCase):
    def test_extrai_tabela(self):
        r = coletar.extrair_leituras(TABELA)
        self.assertEqual(len(r), 3)  # linha sem data e valor absurdo descartados
        self.assertEqual(r[0][1], 2.37)
        self.assertEqual(r[2][0].hour, 17)
        self.assertEqual(r[2][0].utcoffset(), timedelta(hours=-3))

    def test_erro_api(self):
        self.assertEqual(coletar.extrair_leituras("<div>Erro no login da API.</div>"), [])

    def test_colunas_invertidas_sem_thead(self):
        html = "<table><tr><td>valor(m)</td><td>data/hora</td></tr><tr><td>1,5</td><td>2026-12-01 08:00:00</td></tr></table>"
        r = coletar.extrair_leituras(html)
        self.assertEqual(r, [(datetime(2026, 12, 1, 8, 0, tzinfo=coletar.TZ), 1.5)])


class _Srv(BaseHTTPRequestHandler):
    corpo = TABELA

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=UTF-8")
        self.end_headers()
        self.wfile.write(self.corpo.encode())

    def log_message(self, *a):
        pass


class TestFluxo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        coletar.DADOS = self.tmp
        coletar.ARQ_CSV = self.tmp / "leituras.csv"
        coletar.ARQ_JSON = self.tmp / "leituras.json"
        coletar.ARQ_STATUS = self.tmp / "status.json"
        self.srv = HTTPServer(("127.0.0.1", 0), _Srv)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        coletar.URL = f"http://127.0.0.1:{self.srv.server_port}/x?action=a"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_sucesso_dedup_e_poda(self):
        # histórico com uma leitura antiga (>30 dias) e uma repetida
        velho = datetime.now(coletar.TZ) - timedelta(days=31)
        coletar.ARQ_CSV.write_text(
            "timestamp,valor_m\n"
            f"{velho.replace(microsecond=0).isoformat()},1.00\n"
            "2026-12-12T17:30:00-03:00,2.37\n"
        )
        _Srv.corpo = TABELA
        self.assertEqual(coletar.main(), 0)
        d = json.loads(coletar.ARQ_JSON.read_text())
        self.assertEqual(len(d["leituras"]), 3)  # velho podado, 17:30 não duplicou
        st = json.loads(coletar.ARQ_STATUS.read_text())
        self.assertTrue(st["ok"])
        self.assertEqual(st["leituras_novas"], 2)

    def test_falha_preserva_historico(self):
        coletar.ARQ_CSV.write_text("timestamp,valor_m\n2026-12-12T17:30:00-03:00,2.37\n")
        _Srv.corpo = "<div>Erro no login da API.</div>"
        self.assertEqual(coletar.main(), 2)
        st = json.loads(coletar.ARQ_STATUS.read_text())
        self.assertFalse(st["ok"])
        self.assertIn("Erro no login", st["erro"])
        self.assertIn("2.37", coletar.ARQ_CSV.read_text())


if __name__ == "__main__":
    unittest.main()
