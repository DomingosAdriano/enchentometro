#!/usr/bin/env python3
"""
Enchentometro — coletor de nível do Rio Sapucaí.

Busca a tabela que a página da Prefeitura de Santa Rita do Sapucaí carrega
(endpoint admin-ajax.php?action=rs_port_data_grouping, que por sua vez consulta
a API da Ativa Soluções), extrai as colunas "valor (m)" e "data/hora",
acrescenta ao histórico, descarta o que tiver mais de 30 dias e grava:

  data/leituras.csv   histórico canônico (timestamp ISO-8601, valor_m)
  data/leituras.json  o mesmo histórico, no formato lido pela página
  data/status.json    resultado da última tentativa de coleta

Só usa a biblioteca padrão do Python (sem pip install).
Código de saída: 0 = coleta ok; 2 = falha na coleta (histórico preservado).
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

# ----------------------------------------------------------------- configuração
URL = os.environ.get(
    "ENCHENTOMETRO_URL",
    "https://www.pmsrs.mg.gov.br/wp-admin/admin-ajax.php?action=rs_port_data_grouping",
)
# Brasil não tem horário de verão desde 2019: UTC-3 fixo.
TZ = timezone(timedelta(hours=-3))
RETENCAO = timedelta(days=30)
# Faixa plausível para o nível (m). Fora disso, a leitura é descartada.
VALOR_MIN, VALOR_MAX = -1.0, 20.0
# Se a resposta tiver mais de uma tabela com "valor"/"data", qual usar (0 = primeira).
TABELA_INDICE = int(os.environ.get("ENCHENTOMETRO_TABELA", "0"))

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "data"
ARQ_CSV = DADOS / "leituras.csv"
ARQ_JSON = DADOS / "leituras.json"
ARQ_STATUS = DADOS / "status.json"

FORMATOS_DATA = (
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%y %H:%M:%S",
    "%d/%m/%y %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
)


# ------------------------------------------------------------- parser de tabela
class _Tabelas(HTMLParser):
    """Extrai todas as <table> como listas de linhas de texto."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tabelas: list[list[list[str]]] = []
        self._pilha: list[list[list[str]]] = []
        self._linha: list[str] | None = None
        self._celula: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._pilha.append([])
        elif tag == "tr" and self._pilha:
            self._linha = []
        elif tag in ("td", "th") and self._linha is not None:
            self._celula = []
        elif tag == "br" and self._celula is not None:
            self._celula.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._celula is not None and self._linha is not None:
            self._linha.append(" ".join("".join(self._celula).split()))
            self._celula = None
        elif tag == "tr" and self._linha is not None and self._pilha:
            if self._linha:
                self._pilha[-1].append(self._linha)
            self._linha = None
        elif tag == "table" and self._pilha:
            self.tabelas.append(self._pilha.pop())

    def handle_data(self, data):
        if self._celula is not None:
            self._celula.append(data)


def _norm(texto: str) -> str:
    """'Valor (m)' -> 'valorm'; 'Data/Hora' -> 'datahora'."""
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _col_valor(cab: list[str]) -> int | None:
    for i, c in enumerate(cab):
        n = _norm(c)
        if n.startswith("valor") or n in ("nivel", "nivelm"):
            return i
    return None


def _col_data(cab: list[str]) -> int | None:
    for i, c in enumerate(cab):
        n = _norm(c)
        if "data" in n or "hora" in n:
            return i
    return None


def parse_valor(texto: str) -> float | None:
    m = re.search(r"-?\d+(?:[.,]\d+)?", texto.replace("−", "-"))
    if not m:
        return None
    v = float(m.group(0).replace(",", "."))
    return v if VALOR_MIN <= v <= VALOR_MAX else None


def parse_data(texto: str) -> datetime | None:
    t = re.sub(r"(\d)\s*h\s*(\d)", r"\1:\2", texto.replace("às", " "))  # "17h30" -> "17:30"
    t = " ".join(t.split())
    for fmt in FORMATOS_DATA:
        try:
            return datetime.strptime(t, fmt).replace(tzinfo=TZ)
        except ValueError:
            continue
    return None


def extrair_leituras(html: str) -> list[tuple[datetime, float]]:
    """Devolve [(timestamp, valor_m), ...] da tabela de nível na resposta HTML."""
    p = _Tabelas()
    p.feed(html)
    candidatas = []
    for tab in p.tabelas:
        for i, linha in enumerate(tab):
            cv, cd = _col_valor(linha), _col_data(linha)
            if cv is not None and cd is not None and cv != cd:
                candidatas.append((tab[i + 1:], cv, cd))
                break
    if not candidatas:
        return []
    corpo, cv, cd = candidatas[min(TABELA_INDICE, len(candidatas) - 1)]
    leituras = []
    for linha in corpo:
        if max(cv, cd) >= len(linha):
            continue
        ts, v = parse_data(linha[cd]), parse_valor(linha[cv])
        if ts is not None and v is not None:
            leituras.append((ts, v))
    return leituras


# ------------------------------------------------------------------------ rede
def baixar(url: str, tentativas: int = 3) -> str:
    erro: Exception | None = None
    for n in range(tentativas):
        try:
            req = urllib.request.Request(
                f"{url}&ts={int(time.time() * 1000)}",
                headers={
                    "User-Agent": "Enchentometro/1.0 (painel publico do nivel do Rio Sapucai)",
                    "Accept": "text/html",
                },
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
        except (urllib.error.URLError, TimeoutError) as e:
            erro = e
            time.sleep(5 * (n + 1))
    raise RuntimeError(f"falha de rede: {erro}")


# ------------------------------------------------------------------ histórico
def carregar_historico() -> dict[datetime, float]:
    hist: dict[datetime, float] = {}
    if ARQ_CSV.exists():
        with ARQ_CSV.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    hist[datetime.fromisoformat(row["timestamp"])] = float(row["valor_m"])
                except (KeyError, ValueError):
                    continue
    return hist


def gravar_historico(hist: dict[datetime, float], agora: datetime) -> dict[datetime, float]:
    limite = agora - RETENCAO
    hist = {ts: v for ts, v in hist.items() if ts >= limite}
    ordenado = sorted(hist.items())
    DADOS.mkdir(parents=True, exist_ok=True)
    with ARQ_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["timestamp", "valor_m"])
        for ts, v in ordenado:
            w.writerow([ts.isoformat(), f"{v:.2f}"])
    ARQ_JSON.write_text(
        json.dumps(
            {"gerado_em": agora.isoformat(timespec="seconds"),
             "unidade": "m",
             "leituras": [[ts.isoformat(), round(v, 2)] for ts, v in ordenado]},
            ensure_ascii=False, separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    return hist


def gravar_status(**campos) -> None:
    anterior = {}
    if ARQ_STATUS.exists():
        try:
            anterior = json.loads(ARQ_STATUS.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    anterior.update(campos)
    DADOS.mkdir(parents=True, exist_ok=True)
    ARQ_STATUS.write_text(json.dumps(anterior, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------------ main
def main() -> int:
    agora = datetime.now(TZ).replace(microsecond=0)
    hist = carregar_historico()
    try:
        html = baixar(URL)
        novas = extrair_leituras(html)
        if not novas:
            trecho = " ".join(re.sub(r"<[^>]+>", " ", html).split())[:200]
            raise RuntimeError(f"tabela de nível não encontrada na resposta: {trecho!r}")
    except Exception as e:  # noqa: BLE001 — qualquer falha vira status
        gravar_historico(hist, agora)  # aplica a poda de 30 dias mesmo sem dado novo
        gravar_status(ultima_tentativa=agora.isoformat(), ok=False, erro=str(e))
        print(f"[ERRO] {e}", file=sys.stderr)
        return 2

    ineditas = sum(1 for ts, _ in novas if ts not in hist)
    for ts, v in novas:
        hist[ts] = v
    hist = gravar_historico(hist, agora)
    ultima_ts = max(hist)
    gravar_status(
        ultima_tentativa=agora.isoformat(), ok=True, erro=None,
        ultimo_sucesso=agora.isoformat(), ultima_leitura=ultima_ts.isoformat(),
        leituras_na_resposta=len(novas), leituras_novas=ineditas,
        total_historico=len(hist),
    )
    print(f"[OK] {len(novas)} leituras na resposta; histórico com {len(hist)}; última {ultima_ts:%d/%m %H:%M}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
