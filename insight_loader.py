"""Leitor nativo da exportação Insight / Data Export do Capitalism Lab.

Lê diretamente `Insight.html` (ou a pasta do save em `Documents\\My Games\\Capitalism Lab\\EXPORT\\<save>`)
sem precisar de OCR ou digitação manual:
  1. Tenta ler os CSVs em `DATA/` (`firms.csv`, `firm_monthly.csv`, `supply_links.csv`,
     `companies.csv`, `cities.csv`) com separador `,` ou `;`.
  2. Caso `DATA/` não exista, decodifica os pacotes `INSIGHT/*.csv.js` (`zlib64`).
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import re
import urllib.parse
import zlib
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from data_loader import Unidade

MAPA_TIPOS_INSIGHT: dict[str, str] = {
    "hq": "sede",
    "bank_hq": "sede",
    "insurance_hq": "sede",
    "retail": "loja",
    "service": "loja",
    "luxury": "loja",
    "mall": "loja",
    "bank_branch": "loja",
    "insurance_branch": "loja",
    "import": "loja",
    "export": "loja",
    "logist": "loja",
    "warehouse": "loja",
    "web": "loja",
    "telecom": "loja",
    "tv": "loja",
    "publish": "loja",
    "radio": "loja",
    "apartment": "loja",
    "commercial": "loja",
    "factory": "fabrica",
    "rd": "pd",
    "software": "pd",
    "accel": "pd",
    "farm": "fazenda",
    "forest": "fazenda",
    "mine": "mina",
    "oil": "mina",
}


def normalizar_caminho_insight(caminho: str | Path | None = None) -> Path:
    """Aceita URL `file:///...`, caminho de `Insight.html`, pasta do save ou auto-detecta no Windows."""
    if caminho:
        texto = str(caminho).strip().strip('"').strip("'")
        if texto.lower().startswith("file://"):
            parsed = urllib.parse.urlparse(texto)
            raw_path = urllib.parse.unquote(parsed.path)
            if re.match(r"^/[A-Za-z]:/", raw_path):
                raw_path = raw_path[1:]
            p = Path(raw_path)
        else:
            p = Path(texto)

        if p.is_file():
            if p.parent.name.upper() in {"DATA", "INSIGHT"}:
                return p.parent.parent
            return p.parent
        if p.is_dir():
            if p.name.upper() in {"DATA", "INSIGHT"}:
                return p.parent
            if (p / "Insight.html").exists() or (p / "DATA").is_dir() or (p / "INSIGHT").is_dir():
                return p
            # Pode ser a pasta raiz EXPORT contendo vários saves
            saves = _listar_pastas_save(p)
            if saves:
                return saves[0]
        raise FileNotFoundError(f"Caminho do Insight não encontrado: {p}")

    # Auto-detecção na pasta padrão do Windows
    candidatos_raiz = [
        Path.home() / "Documents" / "My Games" / "Capitalism Lab" / "EXPORT",
        Path(os.environ.get("USERPROFILE", ""))
        / "Documents"
        / "My Games"
        / "Capitalism Lab"
        / "EXPORT",
        Path(os.environ.get("USERPROFILE", ""))
        / "OneDrive"
        / "Documents"
        / "My Games"
        / "Capitalism Lab"
        / "EXPORT",
        Path(os.environ.get("USERPROFILE", ""))
        / "OneDrive"
        / "Documentos"
        / "My Games"
        / "Capitalism Lab"
        / "EXPORT",
    ]
    todos_saves: list[Path] = []
    for raiz in candidatos_raiz:
        if raiz.is_dir():
            todos_saves.extend(_listar_pastas_save(raiz))

    if not todos_saves:
        raise FileNotFoundError(
            "Nenhuma pasta de exportação do Insight encontrada automaticamente em "
            "'Documents\\My Games\\Capitalism Lab\\EXPORT'. Passe o caminho com --insight."
        )
    todos_saves.sort(key=_timestamp_save, reverse=True)
    return todos_saves[0]


def _timestamp_save(pasta: Path) -> float:
    alvos = [
        pasta / "Insight.html",
        pasta / "INSIGHT" / "manifest.js",
        pasta / "DATA" / "firms.csv",
        pasta,
    ]
    for alvo in alvos:
        if alvo.exists():
            return alvo.stat().st_mtime
    return 0.0


def _listar_pastas_save(raiz_export: Path) -> list[Path]:
    saves: list[Path] = []
    for item in raiz_export.iterdir():
        if item.is_dir() and (
            (item / "Insight.html").exists()
            or (item / "DATA").is_dir()
            or (item / "INSIGHT").is_dir()
        ):
            saves.append(item)
    saves.sort(key=_timestamp_save, reverse=True)
    return saves


def _ler_texto_tabela(pasta_save: Path, nome_csv: str) -> str | None:
    """Lê `DATA/<nome_csv>` em texto puro ou decodifica `INSIGHT/<nome_csv>.js`."""
    arquivo_csv = pasta_save / "DATA" / nome_csv
    if arquivo_csv.is_file():
        return arquivo_csv.read_text(encoding="utf-8-sig", errors="replace")

    arquivo_js = pasta_save / "INSIGHT" / f"{nome_csv}.js"
    if arquivo_js.is_file():
        conteudo = arquivo_js.read_text(encoding="utf-8", errors="replace")
        return decodificar_insight_csv_js(conteudo)

    return None


def decodificar_insight_csv_js(conteudo_js: str) -> str:
    """Decodifica um arquivo `INSIGHT_DATA.put("<tabela>.csv", {...}, "<payload>")`."""
    match_plain = re.search(
        r'INSIGHT_DATA\.put\(\s*"[^"]+"\s*,\s*(\{[^}]*\})\s*,\s*"([\s\S]*)"\s*\)\s*;?\s*$',
        conteudo_js.strip(),
    )
    if not match_plain:
        raise ValueError("Formato inválido de arquivo INSIGHT/*.csv.js")

    info = json.loads(match_plain.group(1))
    payload = match_plain.group(2)
    enc = info.get("enc", "")
    if enc == "zlib64":
        bruto = zlib.decompress(base64.b64decode(payload))
        return bruto.decode("utf-8-sig", errors="replace")
    return payload.encode("utf-8").decode("unicode_escape")


def _parse_csv_flexivel(texto: str | None) -> list[dict[str, str]]:
    if not texto:
        return []
    linhas = [ln for ln in texto.splitlines() if ln.strip()]
    if not linhas:
        return []
    primeira = linhas[0].lstrip("\ufeff")
    delim = ";" if primeira.count(";") > primeira.count(",") else ","
    linhas[0] = primeira
    reader = csv.DictReader(io.StringIO("\n".join(linhas)), delimiter=delim)
    return list(reader)


def _float_seguro(valor: str | None, padrao: float = 0.0) -> float:
    if valor is None:
        return padrao
    limpo = valor.strip()
    if not limpo:
        return padrao
    # Caso o CSV use vírgula decimal (quando delimitado por ';')
    if "," in limpo and "." not in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return padrao


def _ler_manifest(pasta_save: Path) -> dict[str, Any]:
    manifest_js = pasta_save / "INSIGHT" / "manifest.js"
    if not manifest_js.is_file():
        return {}
    texto = manifest_js.read_text(encoding="utf-8", errors="replace").strip()
    m = re.search(r"INSIGHT_DATA\.manifest\(\s*(\{[\s\S]*\})\s*\)\s*;?\s*$", texto)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return {}


def _meses_entre(data_inicio: str, data_fim: str) -> int:
    try:
        d1 = date.fromisoformat(data_inicio[:10])
        d2 = date.fromisoformat(data_fim[:10])
    except ValueError:
        return 12
    meses = (d2.year - d1.year) * 12 + (d2.month - d1.month)
    return max(meses, 0)


def _calcular_tendencia_3m(serie_lucros: list[float]) -> str:
    if len(serie_lucros) < 3:
        return "estavel"
    p1, p2, p3 = serie_lucros[-3], serie_lucros[-2], serie_lucros[-1]
    base = max(abs(p1), abs(p2), 1.0)
    variacao = (p3 - p1) / base
    if p3 < p2 < p1 or variacao <= -0.10:
        return "caindo"
    if p3 > p2 > p1 or variacao >= 0.10:
        return "subindo"
    return "estavel"


def carregar_dados_insight(
    caminho: str | Path | None = None,
    incluir_subsidiarias: bool = False,
) -> tuple[list[Unidade], dict[str, Any]]:
    """Carrega todas as firmas ativas do jogador a partir do export do Insight.

    Retorna `(unidades, metadados_save)`.
    """
    pasta_save = normalizar_caminho_insight(caminho)
    manifest = _ler_manifest(pasta_save)

    firms_rows = _parse_csv_flexivel(_ler_texto_tabela(pasta_save, "firms.csv"))
    if not firms_rows:
        raise ValueError(
            f"Tabela 'firms.csv' vazia ou ausente em {pasta_save}. "
            "No jogo, abra o Insight (tecla K) para exportar os dados atuais."
        )

    companies_rows = _parse_csv_flexivel(_ler_texto_tabela(pasta_save, "companies.csv"))
    cities_rows = _parse_csv_flexivel(_ler_texto_tabela(pasta_save, "cities.csv"))
    monthly_rows = _parse_csv_flexivel(_ler_texto_tabela(pasta_save, "firm_monthly.csv"))
    supply_rows = _parse_csv_flexivel(_ler_texto_tabela(pasta_save, "supply_links.csv"))
    types_rows = _parse_csv_flexivel(_ler_texto_tabela(pasta_save, "firm_types.csv"))

    # Data e run mais recentes em firms.csv
    ultima_data = max(r.get("date", "") for r in firms_rows)
    runs_na_data = [
        int(_float_seguro(r.get("run"), 0))
        for r in firms_rows
        if r.get("date") == ultima_data
    ]
    ultimo_run = max(runs_na_data) if runs_na_data else 0

    firms_atuais = [
        r
        for r in firms_rows
        if r.get("date") == ultima_data
        and int(_float_seguro(r.get("run"), 0)) == ultimo_run
    ]

    # Identifica empresa(s) do jogador
    player_company_id = str(manifest.get("player_company_id") or "").strip()
    empresas_controladas: set[str] = set()
    nomes_empresas: dict[str, str] = {}

    if companies_rows:
        ultima_data_comp = max(r.get("date", "") for r in companies_rows)
        for r in companies_rows:
            if r.get("date") != ultima_data_comp:
                continue
            cid = (r.get("company_id") or "").strip()
            nomes_empresas[cid] = (r.get("company_name") or "").strip()
            rel = (r.get("player_relation") or "").strip().lower()
            ctype = (r.get("company_type") or "").strip().lower()
            if rel == "main" or ctype == "own":
                if not player_company_id:
                    player_company_id = cid
                empresas_controladas.add(cid)
            elif incluir_subsidiarias and rel in {"operates", "chairman"}:
                empresas_controladas.add(cid)

    if player_company_id:
        empresas_controladas.add(player_company_id)

    # Fallback: se companies.csv não identificou, pega firmas com visible == 1
    if not empresas_controladas:
        empresas_controladas = {
            (r.get("company_id") or "").strip()
            for r in firms_atuais
            if (r.get("visible") or "").strip() == "1"
        }

    # Mapa de cidades e tipos de firma
    cidades: dict[str, str] = {}
    for r in cities_rows:
        cid = (r.get("city_id") or "").strip()
        cname = (r.get("city_name") or "").strip()
        if cid and cname:
            cidades[cid] = cname

    nomes_tipos: dict[str, str] = {}
    for r in types_rows:
        ft = (r.get("firm_type") or "").strip()
        ft_name = (r.get("firm_type_name") or "").strip()
        if ft and ft_name:
            nomes_tipos[ft] = ft_name

    # Histórico mensal por firma (últimos meses completos)
    historico_mensal: dict[str, list[tuple[str, float, float, float]]] = defaultdict(list)
    for r in monthly_rows:
        if (r.get("complete") or "1").strip() == "0":
            continue
        fid = (r.get("firm_id") or "").strip()
        mes = (r.get("month") or "").strip()
        rev = _float_seguro(r.get("revenue"))
        prof = _float_seguro(r.get("profit"))
        exp = _float_seguro(r.get("expenses"))
        historico_mensal[fid].append((mes, rev, prof, exp))

    for fid in historico_mensal:
        historico_mensal[fid].sort(key=lambda item: item[0])

    # Grafo de cadeia vertical interna (supply_links.csv)
    firmas_do_grupo = {
        (r.get("firm_id") or "").strip()
        for r in firms_atuais
        if (r.get("company_id") or "").strip() in empresas_controladas
    }
    dependentes_por_fornecedor: dict[str, set[str]] = defaultdict(set)
    for r in supply_rows:
        comprador_id = (r.get("firm_id") or "").strip()
        fornecedor_id = (r.get("supplier_firm_id") or "").strip()
        if (
            fornecedor_id in firmas_do_grupo
            and comprador_id in firmas_do_grupo
            and comprador_id != fornecedor_id
        ):
            dependentes_por_fornecedor[fornecedor_id].add(comprador_id)

    unidades: list[Unidade] = []
    metadados_firmas: dict[str, dict[str, Any]] = {}

    for r in firms_atuais:
        cid = (r.get("company_id") or "").strip()
        if cid not in empresas_controladas:
            continue

        fid = (r.get("firm_id") or "").strip()
        firm_type_raw = (r.get("firm_type") or "retail").strip().lower()
        tipo_mapeado = MAPA_TIPOS_INSIGHT.get(firm_type_raw, "loja")

        city_id = (r.get("city_id") or "").strip()
        cidade_nome = cidades.get(city_id, f"Cidade {city_id}" if city_id else "")
        nome_bruto = (r.get("firm_name") or "").strip()
        if not nome_bruto:
            rotulo_tipo = nomes_tipos.get(firm_type_raw, firm_type_raw.upper())
            nome_bruto = f"{rotulo_tipo} #{fid}" + (f" ({cidade_nome})" if cidade_nome else "")

        meses_ativos = _meses_entre(r.get("built") or ultima_data, ultima_data)

        serie = historico_mensal.get(fid, [])
        receita_mes = _float_seguro(r.get("revenue_last_month"))
        lucro_mes = _float_seguro(r.get("profit_last_month"))
        if serie and receita_mes == 0.0 and lucro_mes == 0.0:
            receita_mes = serie[-1][1]
            lucro_mes = serie[-1][2]

        # Custo operacional fixo mensal (expenses em firm_monthly já exclui COGS)
        if serie:
            ultimas_despesas = [item[3] for item in serie[-3:] if item[3] > 0]
            custo_fixo = (
                sum(ultimas_despesas) / len(ultimas_despesas)
                if ultimas_despesas
                else max(receita_mes - lucro_mes, abs(min(lucro_mes, 0.0)), 1.0)
            )
            tendencia = _calcular_tendencia_3m([item[2] for item in serie])
        else:
            custo_fixo = max(abs(min(lucro_mes, 0.0)), 1.0)
            tendencia = "caindo" if lucro_mes < 0 else "estavel"

        market_val = _float_seguro(r.get("market_value"))
        land_val = _float_seguro(r.get("land_value"))
        valor_ativos = max(market_val, land_val, 0.0)

        deps = sorted(dependentes_por_fornecedor.get(fid, set()))
        # Centros de P&D e Sede fornecem suporte corporativo interno por natureza
        fornece_interno = bool(deps) or firm_type_raw in {"hq", "rd", "bank_hq", "insurance_hq"}
        contagem_deps = len(deps)

        unidade = Unidade(
            id=fid,
            nome=nome_bruto,
            tipo=tipo_mapeado,
            meses_ativos=meses_ativos,
            receita_mensal=receita_mes,
            lucro_liquido_mensal=lucro_mes,
            valor_ativos=valor_ativos,
            custo_fixo_mensal=custo_fixo,
            fornece_interno=fornece_interno,
            dependentes_ativos=contagem_deps,
            tendencia_lucro_3m=tendencia,
            dependentes_ids=deps,
            valor_terreno=land_val,
        )
        unidades.append(unidade)
        metadados_firmas[fid] = {
            "firm_id": fid,
            "firm_type_raw": firm_type_raw,
            "firm_type_label": nomes_tipos.get(firm_type_raw, firm_type_raw),
            "city_id": city_id,
            "city_name": cidade_nome,
            "company_id": cid,
            "company_name": nomes_empresas.get(
                cid, manifest.get("player_company_name", "Minha Corporação")
            ),
            "profit_12m": _float_seguro(r.get("profit_12m")),
            "revenue_12m": _float_seguro(r.get("revenue_12m")),
            "land_value": land_val,
            "market_value": market_val,
            "utilization_pct": _float_seguro(r.get("utilization_pct")),
        }

    info_save = {
        "pasta_save": str(pasta_save),
        "game_id": manifest.get("game_id", pasta_save.name),
        "data_jogo": ultima_data,
        "player_company_id": player_company_id,
        "player_company_name": nomes_empresas.get(
            player_company_id, manifest.get("player_company_name", "Minha Corporação")
        ),
        "total_firmas": len(unidades),
        "firmas_meta": metadados_firmas,
    }
    return unidades, info_save
