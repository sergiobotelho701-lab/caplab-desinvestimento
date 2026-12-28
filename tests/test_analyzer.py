"""Testes unitários do motor de análise (`analyzer.py`)."""

from analyzer import (
    VEREDITO_FECHAR,
    VEREDITO_MANTER,
    VEREDITO_MANTER_RAMPUP,
    VEREDITO_REESTRUTURAR,
    VEREDITO_REESTRUTURAR_PROTEGIDA,
    VEREDITO_VENDER,
    VEREDITO_VENDER_OPORTUNIDADE,
    ConfigAnalise,
    analisar_portfolio,
    analisar_unidade,
)
from data_loader import Unidade


def _unidade(**overrides) -> Unidade:
    base = dict(
        id="U1",
        nome="Unidade Teste",
        tipo="loja",
        meses_ativos=18,
        receita_mensal=100_000.0,
        lucro_liquido_mensal=20_000.0,
        valor_ativos=1_000_000.0,
        custo_fixo_mensal=30_000.0,
        fornece_interno=False,
        dependentes_ativos=0,
        tendencia_lucro_3m="estavel",
    )
    base.update(overrides)
    return Unidade(**base)


def test_unidade_lucrativa_spread_positivo_manter() -> None:
    cfg = ConfigAnalise(hurdle_rate_anual=0.12)
    u = _unidade(lucro_liquido_mensal=20_000.0, valor_ativos=1_000_000.0)
    r = analisar_unidade(u, cfg)
    assert r.roa_anualizado == 0.24
    assert r.spread_capital == 0.12
    assert r.veredito == VEREDITO_MANTER
    assert r.impacto_financeiro_recuperavel == 0.0


def test_unidade_nova_com_prejuizo_em_rampup() -> None:
    cfg = ConfigAnalise(min_meses_rampup=6)
    u = _unidade(
        meses_ativos=3,
        lucro_liquido_mensal=-15_000.0,
        tendencia_lucro_3m="caindo",
    )
    r = analisar_unidade(u, cfg)
    assert r.veredito == VEREDITO_MANTER_RAMPUP
    assert r.impacto_financeiro_recuperavel == 0.0


def test_fornecedor_interno_com_prejuizo_e_dependentes_reestruturar() -> None:
    cfg = ConfigAnalise(min_meses_rampup=6)
    u = _unidade(
        tipo="fabrica",
        meses_ativos=24,
        lucro_liquido_mensal=-18_000.0,
        valor_ativos=2_000_000.0,
        custo_fixo_mensal=90_000.0,
        fornece_interno=True,
        dependentes_ativos=2,
        tendencia_lucro_3m="caindo",
    )
    r = analisar_unidade(u, cfg)
    assert r.veredito == VEREDITO_REESTRUTURAR_PROTEGIDA
    assert r.indice_dreno_caixa == 0.2
    assert r.impacto_financeiro_recuperavel == 18_000.0 * 12


def test_loja_lucrativa_roa_abaixo_hurdle_vender_oportunidade() -> None:
    cfg = ConfigAnalise(hurdle_rate_anual=0.12)
    u = _unidade(
        tipo="loja",
        lucro_liquido_mensal=5_000.0,
        valor_ativos=1_000_000.0,
        fornece_interno=False,
    )
    r = analisar_unidade(u, cfg)
    assert r.roa_anualizado == 0.06
    assert r.spread_capital == -0.06
    assert r.veredito == VEREDITO_VENDER_OPORTUNIDADE
    assert r.impacto_financeiro_recuperavel == 1_000_000.0


def test_unidade_prejuizo_crescente_sem_dependencia_fechar() -> None:
    cfg = ConfigAnalise(fator_venda_vs_fechamento=6.0, valor_minimo_venda=50_000.0)
    u = _unidade(
        lucro_liquido_mensal=-12_000.0,
        valor_ativos=100_000.0,
        custo_fixo_mensal=30_000.0,  # limiar = 180k
        fornece_interno=False,
        tendencia_lucro_3m="caindo",
    )
    r = analisar_unidade(u, cfg)
    assert r.veredito == VEREDITO_FECHAR
    assert r.impacto_financeiro_recuperavel == 12_000.0 * 12


def test_unidade_prejuizo_crescente_ativos_relevantes_vender() -> None:
    cfg = ConfigAnalise(fator_venda_vs_fechamento=6.0, valor_minimo_venda=50_000.0)
    u = _unidade(
        tipo="mina",
        lucro_liquido_mensal=-20_000.0,
        valor_ativos=1_500_000.0,
        custo_fixo_mensal=50_000.0,  # limiar = 300k
        fornece_interno=False,
        tendencia_lucro_3m="caindo",
    )
    r = analisar_unidade(u, cfg)
    assert r.veredito == VEREDITO_VENDER
    assert r.impacto_financeiro_recuperavel == 20_000.0 * 12 + 1_500_000.0


def test_unidade_prejuizo_estavel_sem_dependencia_reestruturar() -> None:
    u = _unidade(
        lucro_liquido_mensal=-8_000.0,
        fornece_interno=False,
        tendencia_lucro_3m="estavel",
    )
    r = analisar_unidade(u, ConfigAnalise())
    assert r.veredito == VEREDITO_REESTRUTURAR


def test_ordenacao_por_maior_impacto_recuperavel() -> None:
    unidades = [
        _unidade(id="MANTER", lucro_liquido_mensal=30_000.0, valor_ativos=1_000_000.0),
        _unidade(
            id="FECHAR",
            lucro_liquido_mensal=-10_000.0,
            valor_ativos=50_000.0,
            custo_fixo_mensal=20_000.0,
            tendencia_lucro_3m="caindo",
        ),
        _unidade(
            id="VENDER",
            lucro_liquido_mensal=-10_000.0,
            valor_ativos=900_000.0,
            custo_fixo_mensal=20_000.0,
            tendencia_lucro_3m="caindo",
        ),
    ]
    resultados = analisar_portfolio(unidades, ConfigAnalise())
    assert [r.unidade.id for r in resultados] == ["VENDER", "FECHAR", "MANTER"]
