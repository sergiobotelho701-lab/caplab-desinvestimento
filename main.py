"""Ponto de entrada CLI do sistema de análise e demolição em lote via Insight."""

from __future__ import annotations

import argparse
import webbrowser
from pathlib import Path

from analyzer import analisar_portfolio, carregar_config
from batch_demolisher import (
    CALIBRACAO_PADRAO_1080P,
    calibrar_interativo,
    carregar_calibracao,
    carregar_fila,
    executar_demolicao_em_lote,
)
from data_loader import carregar_unidades
from executor import ExecutorAssistido
from insight_loader import carregar_dados_insight
from ocr_adapter import OCRAdapter, carregar_regioes
from planner_html import abrir_painel_no_navegador, gerar_painel_planejamento_html
from reporter import (
    imprimir_tabela_cli,
    salvar_plano_acoes_csv,
    salvar_relatorio_markdown,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Planejamento e demolição em lote para Capitalism Lab "
            "(leitura automática do Insight.html / DATA)."
        )
    )
    parser.add_argument(
        "--insight",
        nargs="?",
        const="AUTO",
        default=None,
        help=(
            "Lê automaticamente o save exportado pelo Insight. "
            "Pode passar o caminho do Insight.html (ou file:///...) ou deixar vazio para auto-detectar."
        ),
    )
    parser.add_argument(
        "--subsidiarias",
        action="store_true",
        help="Inclui também firmas de subsidiárias controladas ao ler o Insight.",
    )
    parser.add_argument(
        "--abrir-painel",
        action="store_true",
        help="Abre automaticamente o painel_demolicao.html no navegador.",
    )
    parser.add_argument(
        "--demolir-lote",
        nargs="?",
        const="AUTO",
        default=None,
        help=(
            "Executa a demolição automática em lote no jogo usando fila_demolicao.json "
            "(procura na pasta atual ou em Downloads)."
        ),
    )
    parser.add_argument(
        "--calibrar",
        action="store_true",
        help="Roda a calibração rápida (20s) das coordenadas dos botões no seu monitor.",
    )
    parser.add_argument(
        "--input",
        default="exemplo_unidades.csv",
        help="Arquivo CSV/JSON manual (usado apenas se --insight não for passado).",
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="Arquivo de configuração JSON. Padrão: config.json",
    )
    parser.add_argument(
        "--ocr",
        action="store_true",
        help="(Legado) Captura dados via OCR.",
    )
    parser.add_argument(
        "--regioes",
        default="regioes_ocr.json",
        help="(Legado) Arquivo JSON com regiões OCR.",
    )
    parser.add_argument(
        "--output-md",
        default="relatorio_desinvestimento.md",
        help="Caminho do relatório Markdown.",
    )
    parser.add_argument(
        "--output-csv",
        default="plano_acoes.csv",
        help="Caminho do plano de ações CSV.",
    )
    parser.add_argument(
        "--output-html",
        default="painel_demolicao.html",
        help="Caminho do painel HTML interativo de demolição em lote.",
    )
    parser.add_argument(
        "--executar",
        action="store_true",
        help="Inicia o executor assistido unitário (dry-run por padrão).",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Habilita cliques reais via PyAutoGUI.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.calibrar:
        calibrar_interativo()
        if args.demolir_lote is None and args.insight is None:
            return 0

    if args.demolir_lote is not None:
        caminho_fila = None if args.demolir_lote == "AUTO" else args.demolir_lote
        fila = carregar_fila(caminho_fila)
        cal = carregar_calibracao()
        if cal is None and args.live:
            print("Nenhuma calibração encontrada ('calibracao_ui.json'). Vamos calibrar uma vez agora:")
            cal = calibrar_interativo()
        elif cal is None:
            cal = CALIBRACAO_PADRAO_1080P
        executar_demolicao_em_lote(fila, cal, dry_run=not args.live)
        return 0

    config = carregar_config(Path(args.config))
    info_save = None

    if args.insight is not None:
        caminho_insight = None if args.insight == "AUTO" else args.insight
        unidades, info_save = carregar_dados_insight(
            caminho_insight, incluir_subsidiarias=args.subsidiarias
        )
        print(
            f"Save carregado: {info_save['game_id']} | Corporação: {info_save['player_company_name']} "
            f"| Data: {info_save['data_jogo']} | Firmas ativas: {info_save['total_firmas']}"
        )
    elif args.ocr:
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

    if info_save is not None:
        painel = gerar_painel_planejamento_html(
            resultados, info_save, config, Path(args.output_html)
        )
        print(f"\nPainel interativo gerado em: {painel.resolve()}")
        if args.abrir_painel:
            abrir_painel_no_navegador(painel)

    if args.executar:
        executor = ExecutorAssistido(dry_run=not args.live)
        executor.executar_plano(resultados)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
