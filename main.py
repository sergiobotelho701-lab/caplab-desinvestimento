"""Ponto de entrada CLI do sistema de análise de desinvestimento."""

from __future__ import annotations

import argparse
from pathlib import Path

from analyzer import analisar_portfolio, carregar_config
from data_loader import carregar_unidades
from executor import ExecutorAssistido
from ocr_adapter import OCRAdapter, carregar_regioes
from reporter import (
    imprimir_tabela_cli,
    salvar_plano_acoes_csv,
    salvar_relatorio_markdown,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Análise de eficiência de capital e desinvestimento assistido "
            "para portfólios do Capitalism Lab."
        )
    )
    parser.add_argument(
        "--input",
        default="exemplo_unidades.csv",
        help="Arquivo de entrada (.csv ou .json). Padrão: exemplo_unidades.csv",
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="Arquivo de configuração JSON. Padrão: config.json",
    )
    parser.add_argument(
        "--ocr",
        action="store_true",
        help="Captura dados automaticamente da tela via OCR (requer mss, pillow, pytesseract).",
    )
    parser.add_argument(
        "--regioes",
        default="regioes_ocr.json",
        help="Arquivo JSON com regiões de captura OCR. Padrão: regioes_ocr.json",
    )
    parser.add_argument(
        "--output-md",
        default="relatorio_desinvestimento.md",
        help="Caminho do relatório Markdown. Padrão: relatorio_desinvestimento.md",
    )
    parser.add_argument(
        "--output-csv",
        default="plano_acoes.csv",
        help="Caminho do plano de ações CSV. Padrão: plano_acoes.csv",
    )
    parser.add_argument(
        "--executar",
        action="store_true",
        help="Inicia o executor assistido (dry-run por padrão).",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Habilita cliques reais via PyAutoGUI (exige --executar e FAILSAFE ativo).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config = carregar_config(Path(args.config))
    if args.ocr:
        lista_regioes = carregar_regioes(Path(args.regioes))
        adapter = OCRAdapter()
        unidades = adapter.extrair_unidades(lista_regioes)
        adapter.exportar_para_csv(unidades, "captura_ocr.csv")
    else:
        unidades = carregar_unidades(Path(args.input))
    resultados = analisar_portfolio(unidades, config)

    imprimir_tabela_cli(resultados)
    salvar_relatorio_markdown(resultados, config, Path(args.output_md))
    salvar_plano_acoes_csv(resultados, Path(args.output_csv))

    if args.executar:
        executor = ExecutorAssistido(dry_run=not args.live)
        executor.executar_plano(resultados)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
