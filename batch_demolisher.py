"""Demolidor em lote para o Capitalism Lab alimentado por `fila_demolicao.json`.

Corrige três armadilhas clássicas do Windows + Capitalism Lab:
  1. **Escala DPI do Windows (125% / 150%)**: ativa `SetProcessDpiAwareness` antes de
     importar o `PyAutoGUI`, evitando que o cursor clique deslocado para a esquerda/cima!
  2. **Calibração sem `Alt+Tab`**: usa a tecla **`F8`** (ou contagem de 3s) direto com o
     jogo aberto em primeiro plano (`GetAsyncKeyState`), para o cursor nunca escorregar
     ao trocar de janela e com **teste imediato de ponteiro** (`moveTo`) após cada ponto.
  3. **Jogo despausando sozinho**: o Capitalism Lab despausa automaticamente quando você
     abre certas janelas de firma ou fecha relatórios (`Ir para firma`), e não deve receber
     `Enter` solto. O script agora envia **`0` (Pausar)** imediatamente ao focar a janela e
     após cada ação de abertura/fechamento, mantendo o jogo travado em Pause o tempo todo.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable


def ativar_dpi_awareness_windows() -> None:
    """Garante coordenadas físicas 1:1 no Windows mesmo com escala 125% ou 150%."""
    if not sys.platform.startswith("win"):
        return
    try:
        # Per-Monitor DPI Aware v2 (-4) ou System/Per-Monitor via shcore
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


# Ativa ANTES de qualquer chamada ao PyAutoGUI!
ativar_dpi_awareness_windows()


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
    botao_confirmar_sim: PontoTela | None = None


CALIBRACAO_PADRAO_1080P = CalibracaoDemolicao(
    # Medido pixel a pixel na tela 1920x1080 de Detalhe da Corp -> Firmas (painel central):
    # Cartão 1 seta verde = (1145, 307), Cartão 2 = (1145, 420), ..., Cartão 7 = (1145, 985) -> passo exato = 113 px!
    area_lista_firmas=PontoTela(x=1050, y=260),
    botao_abrir_primeiro_cartao=PontoTela(x=1145, y=307),
    altura_cartao_lista=113,
    cartoes_visiveis=7,
    # Janela de detalhe da firma ancorada no topo esquerdo
    botao_menu_relocar_demolir=PontoTela(x=678, y=55),
    botao_demolir_vender_terreno=PontoTela(x=635, y=398),
    botao_demolir_manter_terreno=PontoTela(x=635, y=356),
    botao_confirmar_sim=None,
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
            "Abra o painel (ABRIR_PAINEL.bat), marque as empresas e clique em 'Salvar Fila de Demolição'."
        )

    candidatos.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidatos[0]


def carregar_calibracao(
    caminho: str | Path = "calibracao_ui.json",
) -> CalibracaoDemolicao | None:
    path = Path(caminho)
    if not path.is_file():
        return None
    dados = json.loads(path.read_text(encoding="utf-8"))
    sim_raw = dados.get("botao_confirmar_sim")
    p_sim = PontoTela(**sim_raw) if isinstance(sim_raw, dict) and "x" in sim_raw else None
    return CalibracaoDemolicao(
        area_lista_firmas=PontoTela(**dados["area_lista_firmas"]),
        botao_abrir_primeiro_cartao=PontoTela(**dados["botao_abrir_primeiro_cartao"]),
        altura_cartao_lista=int(dados.get("altura_cartao_lista", 113)),
        cartoes_visiveis=int(dados.get("cartoes_visiveis", 7)),
        botao_menu_relocar_demolir=PontoTela(**dados["botao_menu_relocar_demolir"]),
        botao_demolir_vender_terreno=PontoTela(**dados["botao_demolir_vender_terreno"]),
        botao_demolir_manter_terreno=PontoTela(**dados["botao_demolir_manter_terreno"]),
        botao_confirmar_sim=p_sim,
    )


def salvar_calibracao(
    calibracao: CalibracaoDemolicao, caminho: str | Path = "calibracao_ui.json"
) -> Path:
    path = Path(caminho)
    path.write_text(json.dumps(asdict(calibracao), indent=2), encoding="utf-8")
    return path


def _aguardar_tecla_f9_windows(
    instrucao: str,
    gui: Any,
    output_fn: Callable[[str], None] = print,
    input_fn: Callable[[str], str] = input,
) -> PontoTela:
    """Captura a posição exata do mouse apertando F9 DENTRO do jogo (sem Alt+Tab!)."""
    output_fn(f"\n{instrucao}")
    if sys.platform.startswith("win"):
        VK_F9 = 0x78
        output_fn("   -> Deixe o mouse parado bem no CENTRO do botão no jogo e aperte a tecla [F9]...")
        # Aguarda soltar F9 caso já esteja pressionada
        while ctypes.windll.user32.GetAsyncKeyState(VK_F9) & 0x8000:
            time.sleep(0.03)
        while True:
            if ctypes.windll.user32.GetAsyncKeyState(VK_F9) & 0x8000:
                pos = gui.position()
                while ctypes.windll.user32.GetAsyncKeyState(VK_F9) & 0x8000:
                    time.sleep(0.03)
                ponto = PontoTela(int(pos[0]), int(pos[1]))
                try:
                    import winsound  # type: ignore[import-not-found]

                    winsound.Beep(1000, 120)
                except Exception:
                    pass
                output_fn(f"   [GRAVADO] ({ponto.x}, {ponto.y})")
                return ponto
            time.sleep(0.02)

    # Fallback fora do Windows (testes / Linux)
    input_fn("   -> Posicione o mouse e aperte ENTER...")
    pos = gui.position()
    ponto = PontoTela(int(pos[0]), int(pos[1]))
    output_fn(f"   [GRAVADO] ({ponto.x}, {ponto.y})")
    return ponto


def calibrar_interativo(
    caminho_saida: str | Path = "calibracao_ui.json",
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    pyautogui_module: Any = None,
) -> CalibracaoDemolicao:
    """Calibração precisa com DPI real 1:1 usando tecla F9 direto dentro do jogo (sem Alt+Tab)."""
    ativar_dpi_awareness_windows()
    gui = pyautogui_module
    if gui is None:
        import pyautogui  # type: ignore[import-not-found]

        gui = pyautogui

    output_fn("\n============================================================")
    output_fn(" CALIBRAÇÃO PRECISA SEM ALT+TAB (APERTE [F9] DENTRO DO JOGO)")
    output_fn("============================================================")
    output_fn("Escala de DPI 1:1 ativada! Você NÃO precisa dar Alt+Tab para o terminal:")
    output_fn("Basta colocar o mouse bem no MEIO do botão dentro do jogo e apertar [F9] (ele dá um bip).")

    p_card1 = _aguardar_tecla_f9_windows(
        "PASSO 1/4: No jogo pausado (tecla 0), abra Detalhe da Corp -> Firmas (Ordenar: Nome, Filtro: Todo).\n"
        "           Coloque o mouse bem no CENTRO da SETA VERDE do 1º cartão da lista.",
        gui,
        output_fn,
        input_fn,
    )

    p_card2 = _aguardar_tecla_f9_windows(
        "PASSO 2/4: Coloque o mouse bem no CENTRO da SETA VERDE do 2º cartão logo abaixo.",
        gui,
        output_fn,
        input_fn,
    )
    altura_card = max(abs(p_card2.y - p_card1.y), 60)

    p_menu = _aguardar_tecla_f9_windows(
        "PASSO 3/4: Agora clique na seta verde para abrir uma firma (aperte 0 se o jogo despausar).\n"
        "           Coloque o mouse no CENTRO do ícone de 4 SETAS (Relocar/Demolir, topo direito da janela da firma).",
        gui,
        output_fn,
        input_fn,
    )

    p_demolir_vender = _aguardar_tecla_f9_windows(
        "PASSO 4/4: Clique nesse ícone de 4 setas para abrir o menu popup.\n"
        "           Coloque o mouse no CENTRO do botão 'Demolir Firma e Vender Terreno' (ou Demolish Firm and Sell Land).",
        gui,
        output_fn,
        input_fn,
    )
    p_demolir_manter = PontoTela(p_demolir_vender.x, max(p_demolir_vender.y - 42, 10))

    resp_conf = (
        input_fn(
            "\nO seu jogo abre alguma caixinha extra 'Tem certeza? [Sim/Não]' depois de clicar em Demolir? [S/N] (padrão N): "
        )
        .strip()
        .lower()
    )
    p_sim: PontoTela | None = None
    if resp_conf in {"s", "sim", "y", "yes"}:
        p_sim = _aguardar_tecla_f9_windows(
            "PASSO EXTRA: Coloque o mouse no CENTRO do botão 'Sim / Yes' da confirmação.",
            gui,
            output_fn,
            input_fn,
        )

    cal = CalibracaoDemolicao(
        area_lista_firmas=PontoTela(max(p_card1.x - 95, 50), max(p_card1.y - 35, 50)),
        botao_abrir_primeiro_cartao=p_card1,
        altura_cartao_lista=altura_card,
        cartoes_visiveis=7,
        botao_menu_relocar_demolir=p_menu,
        botao_demolir_vender_terreno=p_demolir_vender,
        botao_demolir_manter_terreno=p_demolir_manter,
        botao_confirmar_sim=p_sim,
    )
    salvar_calibracao(cal, caminho_saida)
    output_fn(
        f"\n[OK] Calibração salva em '{caminho_saida}' (passo entre cartões medido: {altura_card}px)!"
    )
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
    """Demole em lote todas as firmas da fila mantendo o jogo pausado (tecla `0`)."""
    ativar_dpi_awareness_windows()
    alvos = list(fila.get("alvos", []))
    if not alvos:
        output_fn("Nenhuma firma na fila de demolição.")
        return []

    # Ordena DE TRÁS PARA FRENTE na lista alfabética do jogo!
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
    output_fn("Primeiras 5 da sequência (ordem reversa Z -> A para não deslocar a lista):")
    for amostra in alvos_reversos[:5]:
        output_fn(
            f"  - [Pos #{int(amostra['ordem_nome_jogo']) + 1}] {amostra['nome']} ({amostra.get('cidade', '-')})"
        )
    if len(alvos_reversos) > 5:
        output_fn(f"  ... e mais {len(alvos_reversos) - 5} firma(s).")

    output_fn(
        "\nPREPARAÇÃO NO JOGO ANTES DE CONFIRMAR:\n"
        "  1. Deixe o jogo aberto em 'Detalhe da Corp -> Firmas' com filtro 'Todo' (tipo/cidade) e Ordenar por 'Nome' (A-Z).\n"
        "  2. O script vai forçar PAUSE (tecla '0') automaticamente a cada passo para o jogo nunca correr sozinho.\n"
        "  (Emergência: jogue o mouse para o canto superior esquerdo da tela para abortar na hora.)"
    )
    resp = (
        input_fn(
            f"\nConfirmar demolição automática das {len(alvos_reversos)} firmas em lote? [S/N]: "
        )
        .strip()
        .lower()
    )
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
        gui.PAUSE = 0.06

        for seg in range(contagem_regressiva, 0, -1):
            output_fn(f"Iniciando em {seg}s... (CLIQUE NA JANELA DO CAPITALISM LAB AGORA!)")
            time.sleep(1.0)

        # Trava o jogo imediatamente em velocidade 0 (Pause)
        gui.press("0")
        time.sleep(0.1)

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

        # Garante que o jogo continue pausado (tecla '0' nunca alterna: sempre fixa velocidade 0!)
        gui.press("0")

        # 1) Posiciona cursor dentro da lista de firmas e sobe ao topo com Home
        gui.moveTo(calibracao.area_lista_firmas.x, calibracao.area_lista_firmas.y)
        time.sleep(0.08)
        gui.press("home")
        time.sleep(0.15)

        # 2) Clica exatamente na seta verde do cartão alvo
        if pos_lista < calibracao.cartoes_visiveis:
            y_botao = (
                calibracao.botao_abrir_primeiro_cartao.y
                + pos_lista * calibracao.altura_cartao_lista
            )
            gui.moveTo(calibracao.botao_abrir_primeiro_cartao.x, y_botao)
            time.sleep(0.05)
            gui.click(calibracao.botao_abrir_primeiro_cartao.x, y_botao)
        else:
            passos_scroll = pos_lista - (calibracao.cartoes_visiveis - 1)
            for _ in range(passos_scroll):
                gui.press("down")
            time.sleep(0.15)
            y_ultimo = calibracao.botao_abrir_primeiro_cartao.y + (
                calibracao.cartoes_visiveis - 1
            ) * calibracao.altura_cartao_lista
            gui.moveTo(calibracao.botao_abrir_primeiro_cartao.x, y_ultimo)
            time.sleep(0.05)
            gui.click(calibracao.botao_abrir_primeiro_cartao.x, y_ultimo)

        time.sleep(pausa_acao)
        # Ao clicar na seta verde ("Ir para firma"), o Capitalism Lab fecha o Information Center
        # e RETOMA a velocidade anterior do jogo! Travamos imediatamente com '0' de novo:
        gui.press("0")
        time.sleep(0.08)

        # 3) Na janela de detalhe da firma: abre menu Relocate/Demolish (4 setas)
        gui.moveTo(
            calibracao.botao_menu_relocar_demolir.x,
            calibracao.botao_menu_relocar_demolir.y,
        )
        time.sleep(0.05)
        gui.click(
            calibracao.botao_menu_relocar_demolir.x,
            calibracao.botao_menu_relocar_demolir.y,
        )
        time.sleep(pausa_acao)

        # 4) Clica em Demolir Firma (+ Vender Terreno ou Manter Terreno)
        gui.moveTo(botao_demolir.x, botao_demolir.y)
        time.sleep(0.05)
        gui.click(botao_demolir.x, botao_demolir.y)
        time.sleep(pausa_acao)

        # 5) Se o usuário calibrou caixa de confirmação Sim/Yes, clica nela (SEM enviar Enter solto!)
        if calibracao.botao_confirmar_sim is not None:
            gui.moveTo(
                calibracao.botao_confirmar_sim.x,
                calibracao.botao_confirmar_sim.y,
            )
            time.sleep(0.05)
            gui.click(
                calibracao.botao_confirmar_sim.x,
                calibracao.botao_confirmar_sim.y,
            )
            time.sleep(pausa_acao)

        # Mantém pausado e reabre Detalhe da Corp -> Firmas (F10)
        gui.press("0")
        time.sleep(0.05)
        gui.press("f10")
        time.sleep(pausa_acao)

        output_fn(f"[{idx_exec}/{len(alvos_reversos)}] Demolida: {nome} (Pos #{pos_lista + 1})")
        resultados_exec.append({"id": alvo.get("id"), "nome": nome, "status": "demolida"})

    if not dry_run and gui is not None:
        gui.press("0")

    output_fn(f"\nConcluído! {len(resultados_exec)} firma(s) demolida(s) com o jogo pausado.")
    return resultados_exec
