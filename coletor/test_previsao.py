"""Testes da previsão. Rodar com:  python -m unittest coletor/test_previsao.py"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import previsao  # noqa: E402

# Formato documentado da Open-Meteo (/v1/forecast), reduzido a 2 dias
API = {
    "latitude": -22.25, "longitude": -45.7, "timezone": "America/Sao_Paulo",
    "hourly_units": {"time": "iso8601", "temperature_2m": "°C", "precipitation_probability": "%",
                     "precipitation": "mm", "weather_code": "wmo code", "is_day": ""},
    "hourly": {
        "time": [f"2026-12-13T{h:02d}:00" for h in range(24)] + [f"2026-12-14T{h:02d}:00" for h in range(24)],
        "temperature_2m": [18.04 + h * 0.3 for h in range(48)],
        "precipitation_probability": [h * 2 for h in range(48)],
        "precipitation": [0.0] * 40 + [1.26] * 8,
        "weather_code": [1] * 12 + [3] * 12 + [61] * 24,
        "is_day": [0] * 6 + [1] * 13 + [0] * 5 + [0] * 6 + [1] * 13 + [0] * 5,
    },
    "daily_units": {"time": "iso8601", "precipitation_sum": "mm"},
    "daily": {
        "time": ["2026-12-13", "2026-12-14"],
        "weather_code": [3, 61],
        "temperature_2m_max": [27.36, 24.1],
        "temperature_2m_min": [16.04, 17.0],
        "precipitation_sum": [0.0, 10.08],
        "precipitation_probability_max": [30, 85],
    },
}


class TestPrevisao(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        previsao.ARQ = self.tmp / "previsao.json"
        self.agora = datetime(2026, 12, 13, 8, 0, tzinfo=previsao.TZ)

    def test_converter(self):
        r = previsao.converter(API, self.agora)
        self.assertEqual(len(r["horas"]), 48)
        self.assertEqual(r["horas"][0], {"t": "2026-12-13T00:00", "temp": 18.0, "prob": 0, "mm": 0.0, "cod": 1, "dia": 0})
        self.assertEqual(r["dias"][1], {"data": "2026-12-14", "cod": 61, "max": 24.1, "min": 17.0, "mm": 10.1, "prob": 85})

    def test_variavel_ausente(self):
        api = json.loads(json.dumps(API))
        del api["hourly"]["precipitation_probability"]
        r = previsao.converter(api, self.agora)
        self.assertIsNone(r["horas"][5]["prob"])

    def test_cache_e_falha(self):
        with mock.patch.object(previsao, "baixar", return_value=API):
            self.assertEqual(previsao.main(), 0)
        primeiro = previsao.ARQ.read_text()
        # ainda atual: não baixa de novo
        with mock.patch.object(previsao, "baixar", side_effect=AssertionError("não deveria baixar")):
            self.assertEqual(previsao.main(), 0)
        # forçado + falha: mantém o arquivo anterior
        with mock.patch.object(previsao, "baixar", side_effect=RuntimeError("rede")):
            self.assertEqual(previsao.main(forcar=True), 1)
        self.assertEqual(previsao.ARQ.read_text(), primeiro)


if __name__ == "__main__":
    unittest.main()
