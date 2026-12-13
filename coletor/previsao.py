#!/usr/bin/env python3
"""
Enchentometro — previsão do tempo para Santa Rita do Sapucaí (Open-Meteo).

Baixa a previsão horária e diária de hoje + 3 dias (temperatura, código do
tempo, precipitação em mm e probabilidade de chuva) e grava data/previsao.json,
que a página lê. Não precisa de chave de API.

A previsão só é baixada de novo se o arquivo tiver mais de ~55 min (o modelo
é atualizado de hora em hora), mesmo com o workflow rodando a cada 15 min.
Falhas aqui não afetam a coleta do nível do rio: o arquivo anterior é mantido.

Código de saída: 0 = ok ou ainda atual; 1 = falha (arquivo anterior preservado).
Fonte: Open-Meteo.com — dados sob licença CC BY 4.0 (exige atribuição).
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

LAT, LON = -22.25222, -45.70333  # Santa Rita do Sapucaí/MG (Open-Meteo geocoding)
TZ = timezone(timedelta(hours=-3))
VALIDADE = timedelta(minutes=55)
URL = os.environ.get(
    "ENCHENTOMETRO_PREVISAO_URL",
    "https://api.open-meteo.com/v1/forecast"
    f"?latitude={LAT}&longitude={LON}"
    "&hourly=temperature_2m,precipitation_probability,precipitation,weather_code,is_day"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max"
    "&timezone=America%2FSao_Paulo&forecast_days=4",
)

RAIZ = Path(__file__).resolve().parent.parent
ARQ = RAIZ / "data" / "previsao.json"


def _r(v, casas=1):
    return None if v is None else round(float(v), casas)


def converter(api: dict, agora: datetime) -> dict:
    """Resposta da Open-Meteo -> formato compacto lido pela página."""
    h, d = api["hourly"], api["daily"]
    n = len(h["time"])

    def col(nome):  # tolera variável ausente (ex.: probabilidade não disponível)
        return h.get(nome) or [None] * n

    temp, pp, mm, cod, dia = (col(k) for k in
                              ("temperature_2m", "precipitation_probability", "precipitation", "weather_code", "is_day"))
    horas = [
        {"t": h["time"][i], "temp": _r(temp[i]), "prob": _r(pp[i], 0), "mm": _r(mm[i]),
         "cod": cod[i], "dia": dia[i]}
        for i in range(n)
    ]
    m = len(d["time"])

    def dcol(nome):
        return d.get(nome) or [None] * m

    dias = [
        {"data": d["time"][i], "cod": dcol("weather_code")[i],
         "max": _r(dcol("temperature_2m_max")[i]), "min": _r(dcol("temperature_2m_min")[i]),
         "mm": _r(dcol("precipitation_sum")[i]), "prob": _r(dcol("precipitation_probability_max")[i], 0)}
        for i in range(m)
    ]
    return {
        "gerado_em": agora.isoformat(timespec="seconds"),
        "fonte": "Open-Meteo.com (CC BY 4.0)",
        "local": {"nome": "Santa Rita do Sapucaí/MG", "lat": LAT, "lon": LON},
        "horas": horas,
        "dias": dias,
    }


def atual(agora: datetime) -> bool:
    try:
        g = datetime.fromisoformat(json.loads(ARQ.read_text(encoding="utf-8"))["gerado_em"])
        return agora - g < VALIDADE
    except (FileNotFoundError, KeyError, ValueError, json.JSONDecodeError):
        return False


def baixar() -> dict:
    erro = None
    for n in range(3):
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": "Enchentometro/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            erro = e
            time.sleep(5 * (n + 1))
    raise RuntimeError(f"falha ao baixar previsão: {erro}")


def main(forcar: bool = False) -> int:
    agora = datetime.now(TZ).replace(microsecond=0)
    if not forcar and atual(agora):
        print("[OK] previsão ainda atual; nada a fazer")
        return 0
    try:
        dados = converter(baixar(), agora)
    except Exception as e:  # noqa: BLE001
        print(f"[ERRO] previsão: {e}", file=sys.stderr)
        return 1
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    ARQ.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[OK] previsão gravada: {len(dados['horas'])} horas, {len(dados['dias'])} dias")
    return 0


if __name__ == "__main__":
    sys.exit(main(forcar="--forcar" in sys.argv))
