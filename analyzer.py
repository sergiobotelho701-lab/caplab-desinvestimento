"""Motor determinístico de análise de eficiência de capital e demolição.

Calibrado para a mecânica real do Capitalism Lab:
- Oferecer firmas à venda é lento e raramente encontra comprador na IA.
- A recuperação imediata de caixa e corte de dreno operacional ocorre via
  **DEMOLIR + VENDER TERRENO** (`land_value` recuperado na hora no caixa, enquanto
  o prédio é baixado contabilmente) ou **DEMOLIR (Manter Terreno)** quando o lote
  vale pouco ou será reaproveitado.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from data_loader import Unidade

VEREDITO_MANTER = "MANTER"
VEREDITO_MANTER_RAMPUP = "MANTER (Ramp-up)"
VEREDITO_REESTRUTURAR = "REESTRUTURAR"
VEREDITO_REESTRUTURAR_PROTEGIDA = "REESTRUTURAR (Protegida por Cadeia Vertical)"
VEREDITO_DEMOLIR_VENDER_TERRENO = "DEMOLIR + VENDER TERRENO"
VEREDITO_DEMOLIR_OPORTUNIDADE = "DEMOLIR + VENDER TERRENO (Custo de Oportunidade)"
VEREDITO_DEMOLIR_MANTER_TERRENO = "DEMOLIR (Manter Terreno)"

# Aliases de retrocompatibilidade para imports existentes
VEREDITO_VENDER = VEREDITO_DEMOLIR_VENDER_TERRENO
VEREDITO_VENDER_OPORTUNIDADE = VEREDITO_DEMOLIR_OPORTUNIDADE
VEREDITO_FECHAR = VEREDITO_DEMOLIR_MANTER_TERRENO

VEREDITOS_DEMOLICAO = {
    VEREDITO_DEMOLIR_VENDER_TERRENO,
    VEREDITO_DEMOLIR_OPORTUNIDADE,
    VEREDITO_DEMOLIR_MANTER_TERRENO,
}

_PRIORIDADE_VEREDITO = {
    VEREDITO_DEMOLIR_VENDER_TERRENO: 0,
    VEREDITO_DEMOLIR_MANTER_TERRENO: 1,
    VEREDITO_DEMOLIR_OPORTUNIDADE: 2,
    VEREDITO_REESTRUTURAR_PROTEGIDA: 3,
    VEREDITO_REESTRUTURAR: 4,
    VEREDITO_MANTER_RAMPUP: 5,
    VEREDITO_MANTER: 6,
}


@dataclass(frozen=True)
class ConfigAnalise:
    """Parâmetros configuráveis para avaliação de capital e demolição."""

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
    plano_acao: str = ""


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


def _valor_caixa_terreno(unidade: Unidade) -> float:
    """Retorna o caixa real recuperável na hora ao demolir e vender o terreno.

    No Insight (`firms.csv`), `valor_terreno` (`land_value`) é o dinheiro exato que
    volta ao caixa na hora ao clicar em 'Demolish Firm and Sell Land'.
    Quando o dado vem de CSV manual sem `valor_terreno` separado, usa `valor_ativos`.
    """
    if unidade.valor_terreno > 0:
        return unidade.valor_terreno
    return max(unidade.valor_ativos, 0.0)


def _gerar_plano_reestruturacao(
    unidade: Unidade, protegida: bool, dreno: float
) -> str:
    """Explica de forma prática o que fazer no Capitalism Lab para reestruturar."""
    tipo = unidade.tipo
    prefixo = (
        f"NÃO DEMOLIR AGORA ({unidade.dependentes_ativos} unidade(s) sua(s) compram dela): "
        if protegida
        else "AJUSTAR OPERAÇÃO ANTES DE DEMOLIR: "
    )
    if tipo == "fabrica":
        return (
            prefixo
            + "1) Suba o preço interno de saída ou troque insumo caro; "
            "2) Reduza unidades ociosas no layout 3x3 ou aplique treinamento; "
            "3) Se o terreno valorizou na cidade, use 'Relocate Firm' para periferia barata."
        )
    if tipo in {"fazenda", "mina"}:
        return (
            prefixo
            + "1) Ajuste preço de transferência para cobrir custo fixo; "
            "2) Corte slots sem demanda ou redirecione excedente (desligue Internal Sale se sobrar capacidade)."
        )
    if tipo in {"pd", "sede"}:
        return (
            "CENTRO DE CUSTO CORPORATIVO (não gera receita direta): "
            "Mantenha se a pesquisa/gestão for estratégica; só reduza salas de P&D se o caixa da holding apertar."
        )
    # Loja / varejo / serviço
    return (
        prefixo
        + f"Dreno atual de {dreno:.2f}x custo fixo. "
        "1) Troque produtos encalhados (baixa utilização/Overall Rating abaixo da média da cidade); "
        "2) Ajuste preço/propaganda; se continuar negativa no próximo trimestre, marque para DEMOLIR."
    )


def analisar_unidade(unidade: Unidade, config: ConfigAnalise) -> ResultadoAnalise:
    """Aplica métricas financeiras e regras de demolição calibradas para o Capitalism Lab."""
    # Capital empatado recuperável de fato = valor do terreno (se disponível) ou valor_ativos
    caixa_terreno = _valor_caixa_terreno(unidade)
    base_capital = max(unidade.valor_ativos, caixa_terreno, 1.0)

    lucro_anualizado = unidade.lucro_liquido_mensal * 12.0
    roa_anualizado = lucro_anualizado / base_capital
    # ROA sobre o caixa vivo do terreno (custo real de oportunidade de manter o prédio em cima do lote)
    roa_sobre_terreno = lucro_anualizado / max(caixa_terreno, 1.0)
    spread_capital = roa_anualizado - config.hurdle_rate_anual
    indice_dreno_caixa = abs(min(unidade.lucro_liquido_mensal, 0.0)) / max(
        unidade.custo_fixo_mensal, 1.0
    )
    margem_liquida = (
        unidade.lucro_liquido_mensal / unidade.receita_mensal
        if unidade.receita_mensal > 0
        else 0.0
    )

    # Sede e P&D são centros de custo por design no jogo: nunca recomendar demolição automática por "custo de oportunidade"
    eh_centro_corporativo = unidade.tipo in {"sede", "pd"}

    # Regras determinísticas em ordem estrita de prioridade
    if unidade.meses_ativos < config.min_meses_rampup:
        veredito = VEREDITO_MANTER_RAMPUP
        justificativa = (
            f"Carência ({unidade.meses_ativos}/{config.min_meses_rampup} meses)"
        )
        plano_acao = "Unidade recém-aberta ganhando tráfego/estoque. Aguardar maturação."
    elif eh_centro_corporativo and unidade.fornece_interno:
        veredito = VEREDITO_REESTRUTURAR_PROTEGIDA if unidade.lucro_liquido_mensal < 0 else VEREDITO_MANTER
        justificativa = (
            f"Suporte corporativo ({unidade.tipo.upper()}); custo ${abs(unidade.lucro_liquido_mensal):,.0f}/mês"
        )
        plano_acao = _gerar_plano_reestruturacao(unidade, True, indice_dreno_caixa)
    elif (
        unidade.fornece_interno
        and unidade.dependentes_ativos > 0
        and unidade.lucro_liquido_mensal < 0
    ):
        veredito = VEREDITO_REESTRUTURAR_PROTEGIDA
        justificativa = (
            f"Protegida: abastece {unidade.dependentes_ativos} firma(s) sua(s); "
            f"dreno {indice_dreno_caixa:.2f}x"
        )
        plano_acao = _gerar_plano_reestruturacao(unidade, True, indice_dreno_caixa)
    elif unidade.lucro_liquido_mensal < 0 and unidade.tendencia_lucro_3m == "caindo":
        limiar_terreno = max(
            unidade.custo_fixo_mensal * config.fator_venda_vs_fechamento,
            config.valor_minimo_venda,
        )
        if caixa_terreno > limiar_terreno:
            veredito = VEREDITO_DEMOLIR_VENDER_TERRENO
            justificativa = (
                f"Prejuízo em queda; demolir e vender lote libera ${caixa_terreno:,.0f}"
            )
            plano_acao = (
                "Demolir prédio + vender terreno na hora para estancar o prejuízo e embolsar o valor do lote."
            )
        else:
            veredito = VEREDITO_DEMOLIR_MANTER_TERRENO
            justificativa = (
                f"Prejuízo em queda; dreno {indice_dreno_caixa:.2f}x (lote baixo valor)"
            )
            plano_acao = (
                "Demolir imediatamente para zerar o custo fixo mensal (manter ou vender o lote barato)."
            )
    elif unidade.lucro_liquido_mensal < 0 and not unidade.fornece_interno:
        veredito = VEREDITO_REESTRUTURAR
        justificativa = (
            f"Prejuízo {unidade.tendencia_lucro_3m}; dreno {indice_dreno_caixa:.2f}x — ajustar mix/preço"
        )
        plano_acao = _gerar_plano_reestruturacao(unidade, False, indice_dreno_caixa)
    elif (
        spread_capital < 0
        and roa_sobre_terreno < config.hurdle_rate_anual
        and caixa_terreno >= config.valor_minimo_venda
        and not unidade.fornece_interno
    ):
        veredito = VEREDITO_DEMOLIR_OPORTUNIDADE
        justificativa = (
            f"ROA {roa_anualizado:.1%} < hurdle {config.hurdle_rate_anual:.1%}; "
            f"lote vale ${caixa_terreno:,.0f}"
        )
        plano_acao = (
            f"Lucro muito baixo para o terreno que ocupa (${caixa_terreno:,.0f}). "
            "Demolir e vender o terreno (ou construir loja/prédio mais rentável no lote)."
        )
    else:
        veredito = VEREDITO_MANTER
        if (
            unidade.receita_mensal > 0
            and margem_liquida < config.margem_minima_aceitavel
        ):
            justificativa = (
                f"Spread {spread_capital:+.1%}; alerta margem baixa ({margem_liquida:.1%})"
            )
            plano_acao = "Operação saudável, mas revise preços/custos para subir a margem acima de 5%."
        elif unidade.fornece_interno and unidade.lucro_liquido_mensal < 0:
            justificativa = "Fornecedor interno sem compradores próprios ativos"
            plano_acao = "Verifique se esta fábrica/fazenda ficou órfã; se ninguém mais compra dela, marque para demolir."
        else:
            justificativa = (
                f"ROA {roa_anualizado:.1%} acima do hurdle ({config.hurdle_rate_anual:.1%})"
            )
            plano_acao = "Manter operação."

    prejuizo_anual_evitado = abs(min(lucro_anualizado, 0.0))
    if veredito in {VEREDITO_DEMOLIR_VENDER_TERRENO, VEREDITO_DEMOLIR_OPORTUNIDADE}:
        impacto = prejuizo_anual_evitado + caixa_terreno
    elif veredito in {
        VEREDITO_DEMOLIR_MANTER_TERRENO,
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
        plano_acao=plano_acao,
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
