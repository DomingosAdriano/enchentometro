#!/usr/bin/env python3
"""Gera dados SIMULADOS (marcados com "demo": true) para testar a página sem a fonte real.

Uso:  python ferramentas/gerar_demo.py <pasta_saida>    (ex.: preview/data)
Nunca grave isto em data/ no repositório publicado.
"""
import json
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=-3))
saida = Path(sys.argv[1] if len(sys.argv) > 1 else "preview/data")
saida.mkdir(parents=True, exist_ok=True)
random.seed(7)

agora = datetime.now(TZ).replace(second=0, microsecond=0)
agora -= timedelta(minutes=agora.minute % 15)
leituras = []
for i in range(7 * 96, -1, -1):
    t = agora - timedelta(minutes=15 * i)
    h = i / 4  # horas atrás
    base = 1.9 + 0.15 * math.sin(h / 24 * 2 * math.pi)
    cheia = 2.3 * math.exp(-((h - 5) / 12) ** 2)           # pulso de cheia com pico ~5 h atrás
    v = base + cheia + random.gauss(0, 0.015)
    if 60 < h < 63:  # buraco de 3 h na coleta (simula falha da fonte)
        continue
    leituras.append([t.isoformat(), round(v, 2)])

(saida / "leituras.json").write_text(json.dumps(
    {"gerado_em": agora.isoformat(), "unidade": "m", "demo": True, "leituras": leituras},
    separators=(",", ":")), encoding="utf-8")
(saida / "status.json").write_text(json.dumps(
    {"ok": True, "erro": None, "ultima_tentativa": agora.isoformat(), "demo": True}, indent=2), encoding="utf-8")
# previsão simulada (hoje + 3 dias), no mesmo formato de coletor/previsao.py
hoje = agora.date()
horas, dias = [], []
codigos_dia = [80, 2, 61, 1]
for d in range(4):
    dia = hoje + timedelta(days=d)
    tmax, tmin = 27 - d, 17 + (d % 2)
    for hh in range(24):
        chuva_tarde = d in (0, 2) and 14 <= hh <= 19
        prob = (70 + 5 * (hh - 14)) if chuva_tarde else max(0, 10 - abs(hh - 14))
        mm = round(0.8 + 0.4 * (hh - 14), 1) if chuva_tarde else 0.0
        temp = tmin + (tmax - tmin) * max(0.0, math.sin((hh - 6) / 16 * math.pi))
        cod = (95 if hh == 16 and d == 0 else 80 if d == 0 else 63) if chuva_tarde else (1 if 7 <= hh <= 12 else 2 if 6 <= hh <= 18 else 1)
        horas.append({"t": f"{dia.isoformat()}T{hh:02d}:00", "temp": round(temp, 1), "prob": min(prob, 100),
                      "mm": mm, "cod": cod, "dia": 1 if 6 <= hh <= 18 else 0})
    soma = round(sum(h["mm"] for h in horas[-24:]), 1)
    dias.append({"data": dia.isoformat(), "cod": codigos_dia[d], "max": tmax, "min": tmin,
                 "mm": soma, "prob": max(h["prob"] for h in horas[-24:])})
(saida / "previsao.json").write_text(json.dumps(
    {"gerado_em": agora.isoformat(), "fonte": "SIMULADO", "demo": True, "horas": horas, "dias": dias},
    ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(f"{len(leituras)} leituras e previsão simuladas em {saida}")
