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
for i in range(30 * 96, -1, -1):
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
print(f"{len(leituras)} leituras simuladas em {saida}")
