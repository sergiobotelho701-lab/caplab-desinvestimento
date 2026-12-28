"""Motor determinístico de análise de eficiência de capital e desinvestimento."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from data_loader import Unidade

VEREDITO_MANTER = "MANTER"
VEREDITO_MANTER_RAMPUP = "MANTER (Ramp-up)"
VEREDITO_REESTRUTURAR = "REESTRUTURAR"
VEREDITO_REESTRUTURAR_PROTEGIDA = "REESTRUTURAR (Protegida por Cadeia Vertical)"
VEREDITO_VENDER = "VENDER"
VEREDITO_VENDER_OPORTUNIDADE = "VENDER (Custo de Oportunidade)"
VEREDITO_FECHAR = "FECHAR"

_PRIORIDADE_VEREDITO = {
    VEREDITO_FECHAR: 0,
    VEREDITO_VENDER: 1,
    VEREDITO_REESTRUTURAR_PROTEGIDA: 2,
    VEREDITO_REESTRUTURAR: 3,
    VEREDITO_VENDER_OPORTUNIDADE: 4,
    VEREDITO_MANTER_RAMPUP: 5,
    VEREDITO_MANTER: 6,
}


@dataclass(frozen=True)
class ConfigAnalise:
    """Parâmetros configuráveis para avaliação de capital."""

    hurdle_rate_anual: float = 0.12
    min_meses_rampup: int = 6
    margem_minima_aceitavel: float = 0.05
    fator_venda_vs_fechamento: float = 6.0
    valor_minimo_venda: float = 50000.0


@dataclass(frozen=True)
class ResultadoAnalise:
    """Resultado consolidado da análise de uma unidade."""

    unidade: Unidade
    lucro_anualizado: float
    roa_anualizado: float
    spread_capital: float
    indice_dreno_caixa: float
    margem_liquida: float
    veredito: str
    justificativa: str
    impacto_financeiro_recuperavel: float


def carregar_config(caminho: str | Path | None = None) -> ConfigAnalise:
    """Carrega parâmetros de `config.json` ou retorna defaults explícitos."""
    if caminho is None:
        return ConfigAnalise()
    path = Path(caminho)
    if not path.exists():
        raise FileNotFoundError(f"Arquivo de configuração não encontrado: {path}")
    with path.open("r", encoding="utf-8") as fh:
        dados = json.load(fh)
    return ConfigAnalise(
        hurdle_rate_anual=float(dados.get("hurdle_rate_anual", 0.12)),
        min_meses_rampup=int(dados.get("min_meses_rampup", 6)),
        margem_minima_aceitavel=float(dados.get("margem_minima_aceitavel", 0.05)),
        fator_venda_vs_fechamento=float(dados.get("fator_venda_vs_fechamento", 6.0)),
        valor_minimo_venda=float(dados.get("valor_minimo_venda", 50000.0)),
    )


def analisar_unidade(unidade: Unidade, config: ConfigAnalise) -> ResultadoAnalise:
    """Aplica métricas financeiras e regras determinísticas em ordem de prioridade."""
    lucro_anualizado = unidade.lucro_liquido_mensal * 12.0
    roa_anualizado = lucro_anualizado / max(unidade.valor_ativos, 1.0)
    spread_capital = roa_anualizado - config.hurdle_rate_anual
    indice_dreno_caixa = abs(min(unidade.lucro_liquido_mensal, 0.0)) / max(
        unidade.custo_fixo_mensal, 1.0
    )
    margem_liquida = (
        unidade.lucro_liquido_mensal / unidade.receita_mensal
        if unidade.receita_mensal > 0
        else 0.0
    )

    # Regras determinísticas em ordem estrita de prioridade
    if unidade.meses_ativos < config.min_meses_rampup:
        veredito = VEREDITO_MANTER_RAMPUP
        justificativa = (
            f"Carência ({unidade.meses_ativos}/{config.min_meses_rampup} meses)"
        )
    elif (
        unidade.fornece_interno
        and unidade.dependentes_ativos > 0
        and unidade.lucro_liquido_mensal < 0
    ):
        veredito = VEREDITO_REESTRUTURAR_PROTEGIDA
        justificativa = (
            f"Protegida: {unidade.dependentes_ativos} dep. ativos; "
            f"dreno {indice_dreno_caixa:.2f}x custo fixo"
        )
    elif unidade.lucro_liquido_mensal < 0 and unidade.tendencia_lucro_3m == "caindo":
        limiar_venda = max(
            unidade.custo_fixo_mensal * config.fator_venda_vs_fechamento,
            config.valor_minimo_venda,
        )
        if unidade.valor_ativos > limiar_venda:
            veredito = VEREDITO_VENDER
            justificativa = (
                f"Prejuízo crescente; ativos recuperam ${unidade.valor_ativos:,.0f}"
            )
        else:
            veredito = VEREDITO_FECHAR
            justificativa = (
                f"Prejuízo crescente; dreno {indice_dreno_caixa:.2f}x e baixo valor residual"
            )
    elif unidade.lucro_liquido_mensal < 0 and not unidade.fornece_interno:
        veredito = VEREDITO_REESTRUTURAR
        justificativa = (
            f"Prejuízo {unidade.tendencia_lucro_3m}; dreno {indice_dreno_caixa:.2f}x"
        )
    elif spread_capital < 0 and not unidade.fornece_interno:
        veredito = VEREDITO_VENDER_OPORTUNIDADE
        justificativa = (
            f"ROA {roa_anualizado:.1%} < hurdle {config.hurdle_rate_anual:.1%}"
        )
    else:
        veredito = VEREDITO_MANTER
        if (
            unidade.receita_mensal > 0
            and margem_liquida < config.margem_minima_aceitavel
        ):
            justificativa = (
                f"Spread {spread_capital:+.1%}; alerta margem {margem_liquida:.1%}"
            )
        elif unidade.fornece_interno and unidade.lucro_liquido_mensal < 0:
            justificativa = "Fornecedor interno (sem dep. ativos listados)"
        else:
            justificativa = (
                f"ROA {roa_anualizado:.1%} acima do hurdle ({config.hurdle_rate_anual:.1%})"
            )

    prejuizo_anual_evitado = abs(min(lucro_anualizado, 0.0))
    if veredito.startswith("VENDER"):
        impacto = prejuizo_anual_evitado + max(unidade.valor_ativos, 0.0)
    elif veredito in {
        VEREDITO_FECHAR,
        VEREDITO_REESTRUTURAR,
        VEREDITO_REESTRUTURAR_PROTEGIDA,
    }:
        impacto = prejuizo_anual_evitado
    else:
        impacto = 0.0

    return ResultadoAnalise(
        unidade=unidade,
        lucro_anualizado=lucro_anualizado,
        roa_anualizado=roa_anualizado,
        spread_capital=spread_capital,
        indice_dreno_caixa=indice_dreno_caixa,
        margem_liquida=margem_liquida,
        veredito=veredito,
        justificativa=justificativa,
        impacto_financeiro_recuperavel=impacto,
    )


def analisar_portfolio(
    unidades: list[Unidade], config: ConfigAnalise | None = None
) -> list[ResultadoAnalise]:
    """Analisa todas as unidades e ordena pelo maior impacto financeiro recuperável."""
    cfg = config or ConfigAnalise()
    resultados = [analisar_unidade(u, cfg) for u in unidades]
    resultados.sort(
        key=lambda r: (
            -r.impacto_financeiro_recuperavel,
            _PRIORIDADE_VEREDITO.get(r.veredito, 99),
            r.unidade.id,
        )
    )
    return resultados
