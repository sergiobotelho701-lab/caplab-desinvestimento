"""Formatação tabular CLI e exportação de relatórios Markdown/CSV."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from analyzer import ConfigAnalise, ResultadoAnalise


def _fmt_moeda(valor: float) -> str:
    sinal = "-" if valor < 0 else ""
    return f"{sinal}${abs(valor):,.0f}"


def _fmt_pct(valor: float, com_sinal: bool = False) -> str:
    if com_sinal:
        return f"{valor:+.1%}"
    return f"{valor:.1%}"


def formatar_tabela_cli(resultados: list[ResultadoAnalise]) -> str:
    """Gera saída tabular enxuta para terminal (sem banners decorativos)."""
    cabecalho = [
        "Nome",
        "Tipo",
        "Lucro/mês",
        "ROA",
        "Spread",
        "Veredito",
        "Justificativa curta",
    ]
    linhas: list[list[str]] = []
    for r in resultados:
        linhas.append(
            [
                r.unidade.nome,
                r.unidade.tipo,
                _fmt_moeda(r.unidade.lucro_liquido_mensal),
                _fmt_pct(r.roa_anualizado),
                _fmt_pct(r.spread_capital, com_sinal=True),
                r.veredito,
                r.justificativa,
            ]
        )

    larguras = [len(col) for col in cabecalho]
    for linha in linhas:
        for i, celula in enumerate(linha):
            larguras[i] = max(larguras[i], len(celula))

    def _render_linha(cols: list[str]) -> str:
        partes = [
            cols[i].ljust(larguras[i]) if i in {0, 1, 5, 6} else cols[i].rjust(larguras[i])
            for i in range(len(cols))
        ]
        return " | ".join(partes)

    separador = "-+-".join("-" * w for w in larguras)
    saida = [_render_linha(cabecalho), separador]
    saida.extend(_render_linha(linha) for linha in linhas)
    return "\n".join(saida)


def imprimir_tabela_cli(resultados: list[ResultadoAnalise]) -> None:
    """Imprime a tabela resumida no terminal."""
    print(formatar_tabela_cli(resultados))


def salvar_relatorio_markdown(
    resultados: list[ResultadoAnalise],
    config: ConfigAnalise,
    caminho: str | Path = "relatorio_desinvestimento.md",
) -> Path:
    """Salva relatório completo em Markdown com resumo numérico e métricas."""
    path = Path(caminho)
    contagem = Counter(r.veredito for r in resultados)

    prejuizo_evitavel_anual = sum(
        abs(min(r.lucro_anualizado, 0.0))
        for r in resultados
        if not r.veredito.startswith("MANTER")
    )
    capital_liberavel = sum(
        (r.unidade.valor_terreno if r.unidade.valor_terreno > 0 else max(r.unidade.valor_ativos, 0.0))
        for r in resultados
        if "VENDER TERRENO" in r.veredito
    )
    impacto_total = sum(r.impacto_financeiro_recuperavel for r in resultados)

    linhas = [
        "# Relatório de Demolição, Terrenos e Eficiência de Capital",
        "",
        "## Como ler os Vereditos (Mecânica do Capitalism Lab)",
        "- **DEMOLIR + VENDER TERRENO**: No Capitalism Lab, colocar empresa à venda demora e quase nunca tem comprador. Demolir o prédio e vender o lote recupera o dinheiro do terreno imediatamente no caixa e zera o prejuízo mensal.",
        "- **DEMOLIR (Manter Terreno)**: A unidade dá prejuízo crescente e o lote vale pouco (ou é alugado/sem terreno próprio). Demolir estanca o sangramento de caixa na hora.",
        "- **REESTRUTURAR**: A empresa está no vermelho, mas a queda não está acelerando (estável ou recuperando). Antes de demolir, vale trocar produtos encalhados, ajustar preço/propaganda ou cortar slots ociosos no layout 3x3.",
        "- **REESTRUTURAR (Protegida por Cadeia Vertical)**: Fábrica, fazenda, mina, P&D ou Sede que abastece outras lojas/fábricas suas. **Não demola no automático**, senão suas lojas ficam sem mercadoria! Suba o preço interno de transferência, reduza capacidade ociosa ou use *Relocate Firm* para terreno mais barato.",
        "",
        "## Parâmetros",
        f"- `hurdle_rate_anual`: {config.hurdle_rate_anual:.1%}",
        f"- `min_meses_rampup`: {config.min_meses_rampup} meses",
        f"- `margem_minima_aceitavel`: {config.margem_minima_aceitavel:.1%}",
        f"- `fator_venda_vs_fechamento`: {config.fator_venda_vs_fechamento:.1f}x custo fixo",
        f"- `valor_minimo_venda`: {_fmt_moeda(config.valor_minimo_venda)}",
        "",
        "## Resumo do Portfólio",
        f"- Total de unidades analisadas: **{len(resultados)}**",
        f"- Prejuízo anual evitável (não-MANTER): **{_fmt_moeda(prejuizo_evitavel_anual)}**",
        f"- Caixa imediato em terrenos (DEMOLIR + VENDER TERRENO): **{_fmt_moeda(capital_liberavel)}**",
        f"- Impacto financeiro recuperável total: **{_fmt_moeda(impacto_total)}**",
        "",
        "### Contagem por Veredito",
        "| Veredito | Quantidade |",
        "| :--- | ---: |",
    ]
    for veredito, qtd in sorted(contagem.items()):
        linhas.append(f"| {veredito} | {qtd} |")

    linhas.extend(
        [
            "",
            "## Priorização de Ações",
            "| ID | Nome | Tipo | Lucro/mês | ROA | Spread | Dreno | Margem | Ativos / Terreno | Impacto Recup. | Veredito | O que fazer |",
            "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | :--- |",
        ]
    )

    for r in resultados:
        u = r.unidade
        acao_md = f"{r.justificativa} — {r.plano_acao}" if r.plano_acao else r.justificativa
        linhas.append(
            f"| {u.id} | {u.nome} | {u.tipo} | {_fmt_moeda(u.lucro_liquido_mensal)} "
            f"| {_fmt_pct(r.roa_anualizado)} | {_fmt_pct(r.spread_capital, com_sinal=True)} "
            f"| {r.indice_dreno_caixa:.2f}x | {_fmt_pct(r.margem_liquida)} "
            f"| {_fmt_moeda(u.valor_terreno if u.valor_terreno > 0 else u.valor_ativos)} | {_fmt_moeda(r.impacto_financeiro_recuperavel)} "
            f"| {r.veredito} | {acao_md} |"
        )

    path.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return path


def salvar_plano_acoes_csv(
    resultados: list[ResultadoAnalise],
    caminho: str | Path = "plano_acoes.csv",
) -> Path:
    """Exporta plano de ações completo e ordenado em CSV."""
    path = Path(caminho)
    colunas = [
        "id",
        "nome",
        "tipo",
        "meses_ativos",
        "receita_mensal",
        "lucro_liquido_mensal",
        "lucro_anualizado",
        "valor_ativos",
        "custo_fixo_mensal",
        "fornece_interno",
        "dependentes_ativos",
        "tendencia_lucro_3m",
        "roa_anualizado",
        "spread_capital",
        "indice_dreno_caixa",
        "margem_liquida",
        "impacto_financeiro_recuperavel",
        "veredito",
        "justificativa",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=colunas)
        writer.writeheader()
        for r in resultados:
            u = r.unidade
            writer.writerow(
                {
                    "id": u.id,
                    "nome": u.nome,
                    "tipo": u.tipo,
                    "meses_ativos": u.meses_ativos,
                    "receita_mensal": f"{u.receita_mensal:.2f}",
                    "lucro_liquido_mensal": f"{u.lucro_liquido_mensal:.2f}",
                    "lucro_anualizado": f"{r.lucro_anualizado:.2f}",
                    "valor_ativos": f"{u.valor_ativos:.2f}",
                    "custo_fixo_mensal": f"{u.custo_fixo_mensal:.2f}",
                    "fornece_interno": u.fornece_interno,
                    "dependentes_ativos": u.dependentes_ativos,
                    "tendencia_lucro_3m": u.tendencia_lucro_3m,
                    "roa_anualizado": f"{r.roa_anualizado:.6f}",
                    "spread_capital": f"{r.spread_capital:.6f}",
                    "indice_dreno_caixa": f"{r.indice_dreno_caixa:.4f}",
                    "margem_liquida": f"{r.margem_liquida:.6f}",
                    "impacto_financeiro_recuperavel": f"{r.impacto_financeiro_recuperavel:.2f}",
                    "veredito": r.veredito,
                    "justificativa": r.justificativa,
                }
            )
    return path
