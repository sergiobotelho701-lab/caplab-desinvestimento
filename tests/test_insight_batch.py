"""Testes unitários do leitor do Insight, painel HTML e demolidor em lote."""

from __future__ import annotations

import base64
import json
import zlib
from pathlib import Path
from types import SimpleNamespace

from analyzer import ConfigAnalise, analisar_portfolio
from batch_demolisher import (
    CALIBRACAO_PADRAO_1080P,
    executar_demolicao_em_lote,
)
from insight_loader import (
    carregar_dados_insight,
    normalizar_caminho_insight,
)
from planner_html import gerar_painel_planejamento_html


def _criar_save_insight_fake(pasta_save: Path, usar_js_zlib: bool = False) -> Path:
    pasta_save.mkdir(parents=True, exist_ok=True)
    (pasta_save / "Insight.html").write_text("<html></html>", encoding="utf-8")
    (pasta_save / "INSIGHT").mkdir(exist_ok=True)
    manifest = {
        "game_id": "NEWupG4mer~253.2",
        "player_company_id": 2,
        "player_company_name": "Easy S.A.",
    }
    (pasta_save / "INSIGHT" / "manifest.js").write_text(
        f"INSIGHT_DATA.manifest({json.dumps(manifest)});", encoding="utf-8"
    )

    tabelas = {
        "companies.csv": (
            "date,run,company_id,company_name,company_type,player_relation\n"
            "2016-02-01,1,2,Easy S.A.,own,main\n"
            "2016-02-01,1,3,Rival Corp,ai,none\n"
        ),
        "cities.csv": (
            "date,run,city_id,city_name\n"
            "2016-02-01,1,1,Mineral\n"
            "2016-02-01,1,2,Sawpit\n"
        ),
        "firm_types.csv": (
            "firm_type,firm_type_name,firm_class,in_game\n"
            "retail,Loja de varejo,A,1\n"
            "factory,Fábrica,A,1\n"
            "hq,SedeHQ,A,1\n"
        ),
        "firms.csv": (
            "date,run,firm_id,firm_type,firm_name,city_id,company_id,built,visible,"
            "revenue_last_month,profit_last_month,revenue_12m,profit_12m,land_value,market_value,utilization_pct\n"
            "2016-02-01,1,10,hq,Easy S.A. Sede,1,2,2000-01-01,1,0,-800000,0,-9600000,5000000,8000000,0\n"
            "2016-02-01,1,11,retail,Easy S.A. Concessionária 001 (Mineral),1,2,2005-01-01,1,9000000,4800000,108000000,57000000,2000000,12000000,28\n"
            "2016-02-01,1,12,retail,Easy S.A. Loja Ruim 002 (Sawpit),2,2,2010-01-01,1,120000,-95000,1500000,-1100000,400000,900000,12\n"
            "2016-02-01,1,13,factory,Easy S.A. Fábrica Interna 001 (Mineral),1,2,2010-01-01,1,500000,-40000,6000000,-480000,1500000,4000000,55\n"
            "2016-02-01,1,99,retail,Rival Store,1,3,2010-01-01,0,,,,0,0,0,0\n"
        ),
        "firm_monthly.csv": (
            "firm_id,month,complete,revenue,profit,expenses\n"
            "12,2015-11-01,1,150000,-50000,80000\n"
            "12,2015-12-01,1,135000,-70000,80000\n"
            "12,2016-01-01,1,120000,-95000,80000\n"
        ),
        "supply_links.csv": (
            "firm_id,floor,slot,product_code,supplier_firm_id,supplier_company_id\n"
            "11,1,1,CAR,13,2\n"
        ),
    }

    if usar_js_zlib:
        for nome, conteudo in tabelas.items():
            comp = base64.b64encode(zlib.compress(conteudo.encode("utf-8"))).decode("ascii")
            js = f'INSIGHT_DATA.put("{nome}",{{"bytes":{len(conteudo)},"enc":"zlib64"}},"{comp}");'
            (pasta_save / "INSIGHT" / f"{nome}.js").write_text(js, encoding="utf-8")
    else:
        (pasta_save / "DATA").mkdir(exist_ok=True)
        for nome, conteudo in tabelas.items():
            (pasta_save / "DATA" / nome).write_text(conteudo, encoding="utf-8")

    return pasta_save / "Insight.html"


def test_carregar_insight_via_file_uri_e_gerar_painel(tmp_path: Path) -> None:
    save_dir = tmp_path / "NEWupG4mer~253.2"
    insight_html = _criar_save_insight_fake(save_dir, usar_js_zlib=False)
    uri = insight_html.as_uri()

    resolvido = normalizar_caminho_insight(uri)
    assert resolvido == save_dir

    unidades, info = carregar_dados_insight(uri)
    # Deve carregar apenas as 4 firmas da Easy S.A. (ignorando Rival Corp)
    assert len(unidades) == 4
    assert info["player_company_name"] == "Easy S.A."

    fab = next(u for u in unidades if u.id == "13")
    assert fab.fornece_interno is True
    assert fab.dependentes_ativos == 1

    loja_ruim = next(u for u in unidades if u.id == "12")
    assert loja_ruim.tendencia_lucro_3m == "caindo"

    resultados = analisar_portfolio(unidades, ConfigAnalise())
    painel = gerar_painel_planejamento_html(
        resultados, info, ConfigAnalise(), tmp_path / "painel.html"
    )
    conteudo_html = painel.read_text(encoding="utf-8")
    assert "Easy S.A. Loja Ruim 002 (Sawpit)" in conteudo_html
    assert "fila_demolicao.json" in conteudo_html


def test_carregar_insight_fallback_zlib64(tmp_path: Path) -> None:
    save_dir = tmp_path / "SaveZlib"
    insight_html = _criar_save_insight_fake(save_dir, usar_js_zlib=True)
    unidades, _ = carregar_dados_insight(insight_html)
    assert len(unidades) == 4


def test_demolidor_em_lote_executa_em_ordem_reversa_az() -> None:
    cliques: list[tuple[int, int]] = []
    teclas: list[str] = []
    fake_gui = SimpleNamespace(
        FAILSAFE=False,
        PAUSE=0.0,
        moveTo=lambda x, y: None,
        click=lambda x, y: cliques.append((x, y)),
        press=lambda k: teclas.append(k),
    )
    fila = {
        "corporacao": "Easy S.A.",
        "modo_demolicao": "vender_terreno",
        "alvos": [
            {"id": "1", "nome": "Alpha Store", "ordem_nome_jogo": 1},
            {"id": "2", "nome": "Omega Store", "ordem_nome_jogo": 9},
            {"id": "3", "nome": "Beta Store", "ordem_nome_jogo": 4},
        ],
    }
    res = executar_demolicao_em_lote(
        fila=fila,
        calibracao=CALIBRACAO_PADRAO_1080P,
        dry_run=False,
        pausa_acao=0.0,
        contagem_regressiva=0,
        input_fn=lambda _: "s",
        output_fn=lambda _: None,
        pyautogui_module=fake_gui,
    )
    assert fake_gui.FAILSAFE is True
    # Deve demolir de baixo para cima na lista A-Z: pos 9 -> pos 4 -> pos 1
    assert [r["id"] for r in res] == ["2", "3", "1"]
    assert teclas.count("f10") == 3
