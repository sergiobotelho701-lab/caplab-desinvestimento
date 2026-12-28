"""Demolidor em lote com VISÃO AUTOMÁTICA para o Capitalism Lab (ZERO calibração).

Não pede nenhuma coordenada ao usuário:
  1. Encontra a janela do Capitalism Lab no Windows sozinho e coloca em primeiro plano.
  2. Tira screenshot em tempo real (`mss` + `OpenCV`) e enxerga os botões reais do jogo:
     - As setas verdes (`Ir para firma`) de cada cartão na lista de Firmas.
     - O ícone de 4 setas (`Relocar / Demolir`) no topo da janela da firma.
     - O popup de Demolição e os botões reais de `Demolir e Vender Terreno` ou `Demolir Apenas Firma`.
  3. Usa cliques físicos Win32 (`SetCursorPos` + `mouse_event`) com DPI Awareness 1:1 e
     mantém o jogo travado em Pause (tecla `0` via hardware scan code).
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from game_vision import (
    AlvoTela,
    ativar_dpi_awareness,
    capturar_tela_bgr,
    clicar_fisico,
    detectar_botao_quatro_setas,
    detectar_botoes_popup_demolicao,
    detectar_setas_verdes_lista,
    enviar_tecla,
    focar_janela_caplab,
    mover_fisico,
)

ativar_dpi_awareness()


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
    area_lista_firmas=PontoTela(x=1050, y=260),
    botao_abrir_primeiro_cartao=PontoTela(x=1145, y=307),
    altura_cartao_lista=113,
    cartoes_visiveis=7,
    botao_menu_relocar_demolir=PontoTela(x=698, y=53),
    botao_demolir_vender_terreno=PontoTela(x=650, y=315),
    botao_demolir_manter_terreno=PontoTela(x=650, y=280),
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


def carregar_fila(caminho: str | Path | None = None) -> dict[str, Any]:
    arq = localizar_fila_demolicao(caminho)
    dados = json.loads(arq.read_text(encoding="utf-8"))
    if "alvos" not in dados or not isinstance(dados["alvos"], list):
        raise ValueError(f"Arquivo de fila inválido: {arq}")
    dados["_arquivo"] = str(arq)
    return dados


def _aguardar_setas_verdes(timeout: float = 3.0) -> list[AlvoTela]:
    fim = time.time() + timeout
    while time.time() < fim:
        tela, ox, oy = capturar_tela_bgr()
        setas = detectar_setas_verdes_lista(tela, ox, oy)
        if setas:
            return setas
        time.sleep(0.15)
    return []


def _aguardar_quatro_setas(timeout: float = 3.0) -> AlvoTela | None:
    fim = time.time() + timeout
    while time.time() < fim:
        tela, ox, oy = capturar_tela_bgr()
        alvo = detectar_botao_quatro_setas(tela, ox, oy)
        if alvo is not None:
            return alvo
        time.sleep(0.15)
    return None


def _aguardar_popup_demolicao(timeout: float = 3.0) -> dict[str, AlvoTela] | None:
    fim = time.time() + timeout
    while time.time() < fim:
        tela, ox, oy = capturar_tela_bgr()
        botoes = detectar_botoes_popup_demolicao(tela, ox, oy)
        if botoes is not None:
            return botoes
        time.sleep(0.15)
    return None


def reabrir_lista_firmas(output_fn: Callable[[str], None] = print) -> list[AlvoTela]:
    """Reabre Central de Informações -> Detalhe da Corp -> firmas (o jogo volta ao mapa após demolir)."""
    from game_vision import localizar_todos_templates

    for tentativa in range(4):
        setas = _aguardar_setas_verdes(timeout=0.8)
        if setas:
            return setas
        if tentativa > 0:
            enviar_tecla("esc", pausa_pos=0.25)
        tela, ox, oy = capturar_tela_bgr()
        altura, largura = tela.shape[:2]
        esc = largura / 1920.0
        aberta = bool(localizar_todos_templates(tela, "menu_detalhe_corp.png", limiar=0.7, offset_x=ox, offset_y=oy))
        if not aberta:
            enviar_tecla("i", pausa_pos=0.6)
            tela, ox, oy = capturar_tela_bgr()
            aberta = bool(localizar_todos_templates(tela, "menu_detalhe_corp.png", limiar=0.7, offset_x=ox, offset_y=oy))
        if not aberta:
            for icone in ("btn_icone_info.png", "btn_minimap_info.png"):
                achados = localizar_todos_templates(tela, icone, limiar=0.7, offset_x=ox, offset_y=oy)
                if achados:
                    clicar_fisico(achados[0].x, achados[0].y, pausa_pos=0.6)
                    break
            tela, ox, oy = capturar_tela_bgr()
        achado = localizar_todos_templates(tela, "menu_detalhe_corp.png", limiar=0.7, offset_x=ox, offset_y=oy)
        if achado:
            cx, cy = achado[0].x, achado[0].y
        else:
            cx, cy = ox + int(95 * esc), oy + int(76 * esc)
        clicar_fisico(cx, cy, pausa_pos=0.5)
        tela, ox, oy = capturar_tela_bgr()
        aba = localizar_todos_templates(tela, "aba_firmas_pt.png", limiar=0.7, offset_x=ox, offset_y=oy)
        if aba:
            fx, fy = aba[0].x, aba[0].y
        else:
            fx, fy = ox + int(486 * esc), oy + int(55 * esc)
        clicar_fisico(fx, fy, pausa_pos=0.5)
        enviar_tecla("0", pausa_pos=0.05)
        setas = _aguardar_setas_verdes(timeout=2.0)
        if setas:
            return setas
    return []


def executar_demolicao_visual(
    fila: dict[str, Any],
    output_fn: Callable[[str], None] = print,
    input_fn: Callable[[str], str] = input,
) -> list[dict[str, Any]]:
    """Enxerga a tela do Capitalism Lab ao vivo e demole em lote sem nenhuma calibração."""
    alvos = list(fila.get("alvos", []))
    if not alvos:
        output_fn("Nenhuma firma na fila de demolição.")
        return []

    alvos_reversos = sorted(
        alvos, key=lambda a: int(a.get("ordem_nome_jogo", 0)), reverse=True
    )
    modo_terreno = fila.get("modo_demolicao", "vender_terreno")
    chave_popup = "vender_terreno" if modo_terreno == "vender_terreno" else "manter_terreno"

    output_fn("\n=== DEMOLIÇÃO AUTOMÁTICA POR VISÃO COMPUTACIONAL (SEM CALIBRAÇÃO) ===")
    output_fn(
        f"Corporação: {fila.get('corporacao', '-')} | Total marcadas para demolir: {len(alvos_reversos)}"
    )
    output_fn(
        f"Modo: {'Demolir Firma e Vender Terreno' if chave_popup == 'vender_terreno' else 'Demolir Apenas a Firma'}"
    )
    output_fn(
        "\nÚNICA COISA QUE VOCÊ PRECISA DEIXAR ABERTA NO JOGO:\n"
        "  -> Abra 'Detalhe da Corp -> Firmas', com filtro 'Todo' (tipo e cidade) e Ordenar por 'Nome'.\n"
        "  -> O próprio programa vai trazer a janela do Capitalism Lab para frente, travar no PAUSE e achar os botões no olho!"
    )

    resp = (
        input_fn(
            f"\nIniciar agora a demolição automática das {len(alvos_reversos)} firmas? [S/N]: "
        )
        .strip()
        .lower()
    )
    if resp not in {"s", "sim", "y", "yes"}:
        output_fn("Operação cancelada.")
        return []

    focou = focar_janela_caplab()
    if not focou:
        output_fn("Trazendo foco manual: clique na janela do Capitalism Lab em 3 segundos...")
        time.sleep(3.0)

    # Força Pause (velocidade 0)
    enviar_tecla("0", pausa_pos=0.1)

    resultados_exec: list[dict[str, Any]] = []

    for idx_exec, alvo in enumerate(alvos_reversos, start=1):
        pos_lista = int(alvo.get("ordem_nome_jogo", 0))
        nome = alvo.get("nome", f"Firma {alvo.get('id')}")

        enviar_tecla("0", pausa_pos=0.05)

        # 1) Enxerga as setas verdes da lista de Firmas na tela!
        setas = reabrir_lista_firmas(output_fn)

        if not setas:
            output_fn(
                f"\n[PARADO] Não encontrei a lista de Firmas na tela antes de '{nome}'.\n"
                "Deixe o jogo aberto em 'Detalhe da Corp -> Firmas' (com os cartões das empresas visíveis) e rode novamente."
            )
            break

        qtd_visiveis = len(setas)
        primeira_seta = setas[0]

        # 2) Posiciona o mouse dentro da coluna da lista (à esquerda da seta verde) e vai para o topo (Home)
        mover_fisico(max(primeira_seta.x - 100, 50), primeira_seta.y - 25)
        time.sleep(0.06)
        enviar_tecla("home", pausa_pos=0.18)

        # Re-lê as setas após o Home para pegar a posição exata de cada cartão visível
        if pos_lista < qtd_visiveis:
            setas_topo = _aguardar_setas_verdes(timeout=1.5) or setas
            indice_slot = min(pos_lista, len(setas_topo) - 1)
            seta_alvo = setas_topo[indice_slot]
        else:
            passos_down = pos_lista - (qtd_visiveis - 1)
            for _ in range(passos_down):
                enviar_tecla("down", pausa_pos=0.03)
            time.sleep(0.16)
            setas_roladas = _aguardar_setas_verdes(timeout=1.5) or setas
            seta_alvo = setas_roladas[-1]

        # 3) Clica exatamente no centro da seta verde detectada visualmente!
        clicar_fisico(seta_alvo.x, seta_alvo.y, pausa_pos=0.25)
        # Trava o Pause na hora (o botão 'Ir para firma' do Capitalism Lab tenta despausar o jogo)
        enviar_tecla("0", pausa_pos=0.08)

        # 4) Enxerga o botão de 4 setas (Relocar / Demolir) na janela da firma que acabou de abrir!
        btn_4setas = _aguardar_quatro_setas(timeout=3.0)
        if btn_4setas is None:
            output_fn(
                f"  [AVISO] Não enxerguei o botão de 4 setas em '{nome}' (pode ser Sede/prédio fixo). Voltando à lista..."
            )
            enviar_tecla("esc", pausa_pos=0.3)
            resultados_exec.append({"id": alvo.get("id"), "nome": nome, "status": "sem_botao_demolir"})
            continue

        clicar_fisico(btn_4setas.x, btn_4setas.y, pausa_pos=0.28)
        enviar_tecla("0", pausa_pos=0.05)

        # 5) Enxerga o popup de Demolir e clica exatamente no botão bege direito!
        botoes_popup = _aguardar_popup_demolicao(timeout=3.0)
        if botoes_popup is None:
            output_fn(f"  [AVISO] Popup de demolição não abriu para '{nome}'. Voltando à lista...")
            enviar_tecla("esc", pausa_pos=0.3)
            resultados_exec.append({"id": alvo.get("id"), "nome": nome, "status": "sem_popup"})
            continue

        btn_demolir = botoes_popup[chave_popup]
        clicar_fisico(btn_demolir.x, btn_demolir.y, pausa_pos=0.30)

        # Mantém pausado e volta para Detalhe da Corp -> Firmas (F10)
        enviar_tecla("0", pausa_pos=0.05)
        enviar_tecla("0", pausa_pos=0.4)  # o jogo volta ao mapa; a lista é reaberta no início do loop

        output_fn(
            f"[{idx_exec}/{len(alvos_reversos)}] Demolida: {nome} (Pos #{pos_lista + 1})"
        )
        resultados_exec.append({"id": alvo.get("id"), "nome": nome, "status": "demolida"})

    enviar_tecla("0", pausa_pos=0.05)
    output_fn(f"\nConcluído! {len(resultados_exec)} firma(s) processada(s).")
    return resultados_exec


def executar_demolicao_em_lote(
    fila: dict[str, Any],
    calibracao: CalibracaoDemolicao = CALIBRACAO_PADRAO_1080P,
    dry_run: bool = False,
    pausa_acao: float = 0.35,
    contagem_regressiva: int = 5,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    pyautogui_module: Any = None,
) -> list[dict[str, Any]]:
    """Executa demolição em lote: usa visão computacional automática por padrão (ou mock em testes)."""
    alvos = list(fila.get("alvos", []))
    if not alvos:
        output_fn("Nenhuma firma na fila de demolição.")
        return []

    alvos_reversos = sorted(
        alvos, key=lambda a: int(a.get("ordem_nome_jogo", 0)), reverse=True
    )

    if dry_run:
        resultados_sim: list[dict[str, Any]] = []
        for idx_exec, alvo in enumerate(alvos_reversos, start=1):
            pos_lista = int(alvo.get("ordem_nome_jogo", 0))
            nome = alvo.get("nome", f"Firma {alvo.get('id')}")
            output_fn(
                f"[{idx_exec}/{len(alvos_reversos)}] [DRY-RUN] Demoliria Pos #{pos_lista + 1}: {nome}"
            )
            resultados_sim.append({"id": alvo.get("id"), "nome": nome, "status": "simulado"})
        return resultados_sim

    # Quando pyautogui_module não é injetado (uso real no Windows), usa 100% Visão Computacional sem calibração!
    if pyautogui_module is None:
        return executar_demolicao_visual(
            fila=fila, output_fn=output_fn, input_fn=input_fn
        )

    # Caminho para testes unitários com mock injetado
    resp = input_fn("Confirmar? [S/N]: ").strip().lower()
    if resp not in {"s", "sim", "y", "yes"}:
        return []

    gui = pyautogui_module
    gui.FAILSAFE = True
    modo_terreno = fila.get("modo_demolicao", "vender_terreno")
    botao_demolir = (
        calibracao.botao_demolir_vender_terreno
        if modo_terreno == "vender_terreno"
        else calibracao.botao_demolir_manter_terreno
    )

    resultados_mock: list[dict[str, Any]] = []
    for alvo in alvos_reversos:
        pos_lista = int(alvo.get("ordem_nome_jogo", 0))
        nome = alvo.get("nome", f"Firma {alvo.get('id')}")
        gui.press("0")
        gui.moveTo(calibracao.area_lista_firmas.x, calibracao.area_lista_firmas.y)
        gui.press("home")
        if pos_lista < calibracao.cartoes_visiveis:
            y_botao = (
                calibracao.botao_abrir_primeiro_cartao.y
                + pos_lista * calibracao.altura_cartao_lista
            )
            gui.click(calibracao.botao_abrir_primeiro_cartao.x, y_botao)
        else:
            for _ in range(pos_lista - (calibracao.cartoes_visiveis - 1)):
                gui.press("down")
            y_ultimo = calibracao.botao_abrir_primeiro_cartao.y + (
                calibracao.cartoes_visiveis - 1
            ) * calibracao.altura_cartao_lista
            gui.click(calibracao.botao_abrir_primeiro_cartao.x, y_ultimo)
        gui.press("0")
        gui.click(
            calibracao.botao_menu_relocar_demolir.x,
            calibracao.botao_menu_relocar_demolir.y,
        )
        gui.click(botao_demolir.x, botao_demolir.y)
        gui.press("f10")
        resultados_mock.append({"id": alvo.get("id"), "nome": nome, "status": "demolida"})
    return resultados_mock


def calibrar_interativo(*args: Any, **kwargs: Any) -> CalibracaoDemolicao:
    """Mantido apenas por compatibilidade de CLI — não é mais necessário."""
    print("Calibração manual desativada: o sistema agora enxerga os botões do jogo automaticamente via OpenCV!")
    return CALIBRACAO_PADRAO_1080P
