"""Demolidor em lote para o Capitalism Lab alimentado por `fila_demolicao.json`.

Como o Capitalism Lab NÃO possui botão nativo de "Demolir todas" e os arquivos do
Insight (`DATA/*.csv`) são somente-leitura (exportados pelo jogo), este módulo
automatiza a demolição em lote direto na interface do jogo sem você precisar fazer
uma a uma:

1. Calibração única de 20 segundos (`calibracao_ui.json`):
   Você posiciona o mouse em 4 pontos uma única vez e aperta ENTER no terminal:
     - Ponto 1: Botão de seta verde ("Ir para firma") do 1º cartão da lista em
                `Detalhe da Corp -> Firmas` (ordenada por `Nome`, filtro `Todo`).
     - Ponto 2: Ícone de 4 setas (`Relocate / Demolish`) no topo direito da janela da firma.
     - Ponto 3: Botão `Demolish Firm and Sell Land` (ou `Demolish Firm Only`) no popup.
     - Ponto 4: Botão `Yes` / `Sim` da caixa de confirmação (se aparecer; ou o mesmo ponto).

2. Execução em lote (`executar_demolicao_em_lote`):
   - Ordena os alvos pela posição na lista alfabética do jogo (`ordem_nome_jogo`).
   - Do **último para o primeiro** (de baixo para cima na lista A-Z!), navega na
     lista com `Home` + `Down` × índice, abre a firma, clica em Demolir, confirma e
     volta à lista (`F10` / `D`).
   - Demolir de trás para frente garante que os índices das firmas anteriores na
     lista alfabética **nunca mudem** conforme as de baixo são demolidas!
   - `pyautogui.FAILSAFE = True` sempre ativo: basta jogar o mouse para o canto
     superior esquerdo `(0, 0)` para abortar instantaneamente.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable


@dataclass(frozen=True)
class PontoTela:
    x: int
    y: int


@dataclass(frozen=True)
class CalibracaoDemolicao:
    area_lista_firmas: PontoTela
    botao_abrir_primeiro_cartao: PontoTela
    altura_cartao_lista: int
    cartoes_visiveis: int
    botao_menu_relocar_demolir: PontoTela
    botao_demolir_vender_terreno: PontoTela
    botao_demolir_manter_terreno: PontoTela
    botao_confirmar_sim: PontoTela


CALIBRACAO_PADRAO_1080P = CalibracaoDemolicao(
    # Baseado no layout 1920x1080 de Detalhe da Corp -> Firmas (painel central)
    area_lista_firmas=PontoTela(x=1050, y=260),
    botao_abrir_primeiro_cartao=PontoTela(x=1142, y=300),
    altura_cartao_lista=102,
    cartoes_visiveis=7,
    # Janela de detalhe da firma ancorada no topo esquerdo
    botao_menu_relocar_demolir=PontoTela(x=678, y=55),
    botao_demolir_vender_terreno=PontoTela(x=635, y=398),
    botao_demolir_manter_terreno=PontoTela(x=635, y=356),
    botao_confirmar_sim=PontoTela(x=455, y=420),
)


def localizar_fila_demolicao(caminho: str | Path | None = None) -> Path:
    """Encontra `fila_demolicao.json` na pasta atual ou o mais recente em `Downloads`."""
    if caminho:
        p = Path(caminho)
        if p.is_file():
            return p
        raise FileNotFoundError(f"Arquivo de fila não encontrado: {p}")

    local = Path("fila_demolicao.json")
    candidatos: list[Path] = []
    if local.is_file():
        candidatos.append(local)

    pastas_downloads = [
        Path.home() / "Downloads",
        Path(os.environ.get("USERPROFILE", "")) / "Downloads",
    ]
    for pasta in pastas_downloads:
        if pasta.is_dir():
            candidatos.extend(pasta.glob("fila_demolicao*.json"))

    if not candidatos:
        raise FileNotFoundError(
            "Nenhum arquivo 'fila_demolicao.json' encontrado na pasta do projeto nem em Downloads.\n"
            "Abra o 'painel_demolicao.html', marque as empresas e clique em 'Baixar fila_demolicao.json'."
        )

    candidatos.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidatos[0]


def carregar_calibracao(caminho: str | Path = "calibracao_ui.json") -> CalibracaoDemolicao | None:
    path = Path(caminho)
    if not path.is_file():
        return None
    dados = json.loads(path.read_text(encoding="utf-8"))
    return CalibracaoDemolicao(
        area_lista_firmas=PontoTela(**dados["area_lista_firmas"]),
        botao_abrir_primeiro_cartao=PontoTela(**dados["botao_abrir_primeiro_cartao"]),
        altura_cartao_lista=int(dados.get("altura_cartao_lista", 102)),
        cartoes_visiveis=int(dados.get("cartoes_visiveis", 7)),
        botao_menu_relocar_demolir=PontoTela(**dados["botao_menu_relocar_demolir"]),
        botao_demolir_vender_terreno=PontoTela(**dados["botao_demolir_vender_terreno"]),
        botao_demolir_manter_terreno=PontoTela(**dados["botao_demolir_manter_terreno"]),
        botao_confirmar_sim=PontoTela(**dados["botao_confirmar_sim"]),
    )


def salvar_calibracao(
    calibracao: CalibracaoDemolicao, caminho: str | Path = "calibracao_ui.json"
) -> Path:
    path = Path(caminho)
    path.write_text(json.dumps(asdict(calibracao), indent=2), encoding="utf-8")
    return path


def calibrar_interativo(
    caminho_saida: str | Path = "calibracao_ui.json",
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    pyautogui_module: Any = None,
) -> CalibracaoDemolicao:
    """Guia o usuário em 4 capturas rápidas de posição do mouse (uma única vez)."""
    gui = pyautogui_module
    if gui is None:
        import pyautogui  # type: ignore[import-not-found]

        gui = pyautogui

    output_fn("\n=== CALIBRAÇÃO RÁPIDA (UMA ÚNICA VEZ — 20 SEGUNDOS) ===")
    output_fn("Você NÃO precisa clicar no jogo para gravar: apenas coloque o cursor em cima do botão,")
    output_fn("volte para esta janela com Alt+Tab (sem mexer o mouse) e aperte ENTER.\n")

    input_fn(
        "1/5) No jogo, abra Detalhe da Corp -> Firmas (Ordenar: Nome, Filtro: Todo).\n"
        "     Coloque o mouse sobre o botão de SETA VERDE do 1º cartão da lista e aperte ENTER..."
    )
    pos1 = gui.position()
    p_card1 = PontoTela(int(pos1[0]), int(pos1[1]))

    input_fn(
        "2/5) Coloque o mouse sobre o botão de SETA VERDE do 2º cartão logo abaixo e aperte ENTER..."
    )
    pos2 = gui.position()
    altura_card = max(abs(int(pos2[1]) - p_card1.y), 60)

    input_fn(
        "3/5) Agora clique na seta verde para abrir qualquer firma.\n"
        "     Coloque o mouse sobre o ícone de 4 SETAS (Relocar/Demolir, canto superior direito da janela da firma) e aperte ENTER..."
    )
    pos3 = gui.position()
    p_menu = PontoTela(int(pos3[0]), int(pos3[1]))

    input_fn(
        "4/5) Clique nesse ícone de 4 setas para abrir o popup.\n"
        "     Coloque o mouse sobre o botão 'Demolir Firma e Vender Terreno' (ou equivalente) e aperte ENTER..."
    )
    pos4 = gui.position()
    p_demolir_vender = PontoTela(int(pos4[0]), int(pos4[1]))
    p_demolir_manter = PontoTela(p_demolir_vender.x, max(p_demolir_vender.y - 42, 10))

    input_fn(
        "5/5) Se o jogo mostrar uma caixa de confirmação 'Sim / Yes' ao clicar em Demolir,\n"
        "     coloque o mouse sobre o botão 'Sim / Yes' e aperte ENTER (podes cancelar depois, ou se não houver confirmação, só aperte ENTER no mesmo lugar)..."
    )
    pos5 = gui.position()
    p_sim = PontoTela(int(pos5[0]), int(pos5[1]))

    cal = CalibracaoDemolicao(
        area_lista_firmas=PontoTela(max(p_card1.x - 90, 50), max(p_card1.y - 30, 50)),
        botao_abrir_primeiro_cartao=p_card1,
        altura_cartao_lista=altura_card,
        cartoes_visiveis=7,
        botao_menu_relocar_demolir=p_menu,
        botao_demolir_vender_terreno=p_demolir_vender,
        botao_demolir_manter_terreno=p_demolir_manter,
        botao_confirmar_sim=p_sim,
    )
    salvar_calibracao(cal, caminho_saida)
    output_fn(f"\nCalibração salva em '{caminho_saida}'. Não precisará repetir nas próximas vezes!\n")
    return cal


def carregar_fila(caminho: str | Path | None = None) -> dict[str, Any]:
    arq = localizar_fila_demolicao(caminho)
    dados = json.loads(arq.read_text(encoding="utf-8"))
    if "alvos" not in dados or not isinstance(dados["alvos"], list):
        raise ValueError(f"Arquivo de fila inválido: {arq}")
    dados["_arquivo"] = str(arq)
    return dados


def executar_demolicao_em_lote(
    fila: dict[str, Any],
    calibracao: CalibracaoDemolicao,
    dry_run: bool = False,
    pausa_acao: float = 0.35,
    contagem_regressiva: int = 5,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    pyautogui_module: Any = None,
) -> list[dict[str, Any]]:
    """Demole em lote todas as firmas da fila com UMA única confirmação de lote."""
    alvos = list(fila.get("alvos", []))
    if not alvos:
        output_fn("Nenhuma firma na fila de demolição.")
        return []

    # Ordena DE TRÁS PARA FRENTE na lista alfabética do jogo!
    # Assim, quando a firma #50 é demolida, as firmas #1..#49 continuam exatamente na mesma posição!
    alvos_reversos = sorted(
        alvos, key=lambda a: int(a.get("ordem_nome_jogo", 0)), reverse=True
    )

    modo_terreno = fila.get("modo_demolicao", "vender_terreno")
    botao_demolir = (
        calibracao.botao_demolir_vender_terreno
        if modo_terreno == "vender_terreno"
        else calibracao.botao_demolir_manter_terreno
    )

    output_fn(
        f"\n=== DEMOLIÇÃO EM LOTE ({'SIMULAÇÃO / DRY-RUN' if dry_run else 'EXECUÇÃO REAL NO JOGO'}) ==="
    )
    output_fn(
        f"Corporação: {fila.get('corporacao', '-')} | Total marcadas para demolir: {len(alvos_reversos)}"
    )
    output_fn(
        f"Modo: {'Demolir e Vender Terreno' if modo_terreno == 'vender_terreno' else 'Demolir Apenas Prédio'}"
    )
    output_fn("Primeiras 5 da sequência (ordem reversa A-Z para preservar posições na lista):")
    for amostra in alvos_reversos[:5]:
        output_fn(
            f"  - [Pos #{int(amostra['ordem_nome_jogo']) + 1}] {amostra['nome']} ({amostra.get('cidade', '-')})"
        )
    if len(alvos_reversos) > 5:
        output_fn(f"  ... e mais {len(alvos_reversos) - 5} firma(s).")

    output_fn(
        "\nPREPARAÇÃO NO JOGO ANTES DE CONFIRMAR:\n"
        "  1. Pause o jogo (tecla 0).\n"
        "  2. Deixe aberto em 'Detalhe da Corp -> Firmas' com filtro 'Todo' (tipo/cidade) e Ordenar por 'Nome' (A-Z).\n"
        "  (Emergência: mova o mouse rápido para o canto superior esquerdo da tela para parar na hora.)"
    )
    resp = input_fn(
        f"\nConfirmar demolição automática das {len(alvos_reversos)} firmas em lote? [S/N]: "
    ).strip().lower()
    if resp not in {"s", "sim", "y", "yes"}:
        output_fn("Operação cancelada pelo usuário.")
        return []

    gui = None
    if not dry_run:
        gui = pyautogui_module
        if gui is None:
            import pyautogui  # type: ignore[import-not-found]

            gui = pyautogui
        gui.FAILSAFE = True
        gui.PAUSE = 0.08

        for seg in range(contagem_regressiva, 0, -1):
            output_fn(f"Iniciando em {seg}s... (clique na janela do Capitalism Lab!)")
            time.sleep(1.0)

    resultados_exec: list[dict[str, Any]] = []

    for idx_exec, alvo in enumerate(alvos_reversos, start=1):
        pos_lista = int(alvo.get("ordem_nome_jogo", 0))
        nome = alvo.get("nome", f"Firma {alvo.get('id')}")

        if dry_run:
            output_fn(
                f"[{idx_exec}/{len(alvos_reversos)}] [DRY-RUN] Demoliria Pos #{pos_lista + 1}: {nome}"
            )
            resultados_exec.append({"id": alvo.get("id"), "nome": nome, "status": "simulado"})
            continue

        assert gui is not None
        gui.FAILSAFE = True

        # 1) Posiciona cursor dentro da lista de firmas e vai para o topo com Home
        gui.moveTo(calibracao.area_lista_firmas.x, calibracao.area_lista_firmas.y)
        time.sleep(0.08)
        gui.press("home")
        time.sleep(0.15)

        # 2) Navega até o índice exato da firma:
        #    No painel de Firmas com 7 cartões visíveis, cada `pgdn` ou `down` rola a lista.
        #    Se pos_lista < cartoes_visiveis, clicamos direto no cartão (pos_lista);
        #    caso contrário, rolamos `pos_lista` linhas para baixo com `down` e clicamos no último/1º cartão,
        #    ou rolamos com `down` a partir do topo mantendo o cartão alvo visível.
        if pos_lista < calibracao.cartoes_visiveis:
            y_botao = (
                calibracao.botao_abrir_primeiro_cartao.y
                + pos_lista * calibracao.altura_cartao_lista
            )
            gui.click(calibracao.botao_abrir_primeiro_cartao.x, y_botao)
        else:
            # Rola a lista `pos_lista - (cartoes_visiveis - 1)` posições para que o item alvo
            # fique exatamente no último slot visível da janela
            passos_scroll = pos_lista - (calibracao.cartoes_visiveis - 1)
            for _ in range(passos_scroll):
                gui.press("down")
            time.sleep(0.15)
            y_ultimo = calibracao.botao_abrir_primeiro_cartao.y + (
                calibracao.cartoes_visiveis - 1
            ) * calibracao.altura_cartao_lista
            gui.click(calibracao.botao_abrir_primeiro_cartao.x, y_ultimo)

        time.sleep(pausa_acao)

        # 3) Na janela de detalhe da firma: abre menu Relocate/Demolish (4 setas)
        gui.click(
            calibracao.botao_menu_relocar_demolir.x,
            calibracao.botao_menu_relocar_demolir.y,
        )
        time.sleep(pausa_acao)

        # 4) Clica em Demolir Firma (+ Vender Terreno ou Manter Terreno)
        gui.click(botao_demolir.x, botao_demolir.y)
        time.sleep(pausa_acao)

        # 5) Confirma diálogo Yes/Sim (ou Enter)
        gui.click(
            calibracao.botao_confirmar_sim.x,
            calibracao.botao_confirmar_sim.y,
        )
        gui.press("enter")
        time.sleep(pausa_acao)

        # 6) Reabre Detalhe da Corp (F10) — o Capitalism Lab lembra a última aba aberta (Firmas)
        gui.press("f10")
        time.sleep(pausa_acao)

        output_fn(f"[{idx_exec}/{len(alvos_reversos)}] Demolida: {nome} (Pos #{pos_lista + 1})")
        resultados_exec.append({"id": alvo.get("id"), "nome": nome, "status": "demolida"})

    output_fn(f"\nConcluído! {len(resultados_exec)} firma(s) processada(s).")
    return resultados_exec
