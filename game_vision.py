"""Visão computacional e controle nativo Win32 para o Capitalism Lab (ZERO calibração).

Encontra a janela do Capitalism Lab sozinho, coloca em foco, tira screenshot em tempo real
e localiza visualmente os botões exatos na tela (independente de idioma, resolução ou
escala DPI de 100% / 125% / 150% do Windows):

  - Todas as setas verdes ("Ir para firma") visíveis na lista de Firmas (`btn_seta_verde.png`).
  - O ícone de 4 setas ("Relocar / Demolir") no topo da janela da firma (`btn_quatro_setas.png`).
  - O popup de Demolição (`popup_terreno.png`) e a posição exata dos botões beige
    de **Demolir Firma Apenas** (botão superior direito) e **Demolir Firma e Vender Terreno**
    (botão inferior direito) detectados diretamente pelos pixels do próprio popup!
"""

from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent / "assets"


def ativar_dpi_awareness() -> None:
    if not sys.platform.startswith("win"):
        return
    for fn in (
        lambda: ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)),
        lambda: ctypes.windll.shcore.SetProcessDpiAwareness(2),
        lambda: ctypes.windll.user32.SetProcessDPIAware(),
    ):
        try:
            fn()
            return
        except Exception:
            continue


ativar_dpi_awareness()


@dataclass(frozen=True)
class AlvoTela:
    x: int
    y: int
    confianca: float
    escala: float = 1.0


def focar_janela_caplab() -> bool:
    """Procura a janela do Capitalism Lab no Windows e traz para frente automaticamente."""
    if not sys.platform.startswith("win"):
        return False

    user32 = ctypes.windll.user32
    encontrada: list[int] = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        titulo = buf.value.lower()
        if "capitalism lab" in titulo or "capmain" in titulo:
            encontrada.append(hwnd)
            return False
        return True

    user32.EnumWindows(WNDENUMPROC(_callback), 0)
    if not encontrada:
        return False

    hwnd = encontrada[0]
    SW_RESTORE = 9
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)
    return True


def verificar_emergencia_canto_superior_esquerdo() -> None:
    """Freio de segurança: se o mouse estiver em (0..5, 0..5), aborta imediatamente."""
    if not sys.platform.startswith("win"):
        return

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    pt = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    if pt.x <= 5 and pt.y <= 5:
        raise KeyboardInterrupt(
            "Abortado pelo usuário (mouse movido para o canto superior esquerdo)."
        )


def clicar_fisico(x: int, y: int, pausa_pos: float = 0.08) -> None:
    """Move o cursor usando `SetCursorPos` nativo do Win32 e envia clique real."""
    verificar_emergencia_canto_superior_esquerdo()
    if sys.platform.startswith("win"):
        user32 = ctypes.windll.user32
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.05)
        MOUSEEVENTF_LEFTDOWN = 0x0002
        MOUSEEVENTF_LEFTUP = 0x0004
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.04)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(pausa_pos)
        return

    import pyautogui  # type: ignore[import-not-found]

    pyautogui.click(int(x), int(y))
    time.sleep(pausa_pos)


def mover_fisico(x: int, y: int) -> None:
    verificar_emergencia_canto_superior_esquerdo()
    if sys.platform.startswith("win"):
        ctypes.windll.user32.SetCursorPos(int(x), int(y))
        time.sleep(0.04)
        return
    import pyautogui  # type: ignore[import-not-found]

    pyautogui.moveTo(int(x), int(y))


def enviar_tecla(tecla: str, pausa_pos: float = 0.06) -> None:
    """Envia tecla com ScanCode de hardware (DirectInput/Win32) para o jogo reconhecer sempre."""
    verificar_emergencia_canto_superior_esquerdo()
    mapa_vk_scan = {
        "0": (0x30, 0x0B, False),
        "home": (0x24, 0x47, True),
        "down": (0x28, 0x50, True),
        "up": (0x26, 0x48, True),
        "pgdn": (0x22, 0x51, True),
        "f10": (0x79, 0x44, False),
        "esc": (0x1B, 0x01, False),
        "enter": (0x0D, 0x1C, False),
    }
    if sys.platform.startswith("win") and tecla.lower() in mapa_vk_scan:
        vk, scan, extended = mapa_vk_scan[tecla.lower()]
        user32 = ctypes.windll.user32
        KEYEVENTF_EXTENDEDKEY = 0x0001
        KEYEVENTF_KEYUP = 0x0002
        flags_down = KEYEVENTF_EXTENDEDKEY if extended else 0
        flags_up = flags_down | KEYEVENTF_KEYUP
        user32.keybd_event(vk, scan, flags_down, 0)
        time.sleep(0.03)
        user32.keybd_event(vk, scan, flags_up, 0)
        time.sleep(pausa_pos)
        return

    import pyautogui  # type: ignore[import-not-found]

    pyautogui.press(tecla)
    time.sleep(pausa_pos)


def _escolher_monitor(monitores: list[dict[str, int]]) -> dict[str, int]:
    """Escolhe o monitor do jogo: CAPLAB_MONITOR=n força; senão o da janela em foco (suporta segunda tela)."""
    import os

    if len(monitores) <= 2:
        return monitores[1] if len(monitores) > 1 else monitores[0]
    forcado = os.environ.get("CAPLAB_MONITOR", "").strip()
    if forcado.isdigit() and 1 <= int(forcado) < len(monitores):
        return monitores[int(forcado)]
    try:
        class _R(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        rc = _R()
        user32.GetWindowRect(user32.GetForegroundWindow(), ctypes.byref(rc))
        cx, cy = (rc.l + rc.r) // 2, (rc.t + rc.b) // 2
        for m in monitores[1:]:
            if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                return m
    except Exception:
        pass
    return monitores[1]


def capturar_tela_bgr() -> tuple[Any, int, int]:
    """Captura o monitor principal (ou tela virtual) em array BGR numpy + offset `(left, top)`."""
    import cv2  # type: ignore[import-not-found]
    import mss  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    with mss.mss() as sct:
        mon = _escolher_monitor(sct.monitors)
        raw = np.array(sct.grab(mon))
        bgr = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
        return bgr, int(mon["left"]), int(mon["top"])


def _carregar_template_bgr(nome_arquivo: str) -> Any:
    import cv2  # type: ignore[import-not-found]

    caminho = ASSETS_DIR / nome_arquivo
    img = cv2.imread(str(caminho), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(f"Template visual não encontrado: {caminho}")
    return img


def localizar_todos_templates(
    tela_bgr: Any,
    nome_template: str,
    limiar: float = 0.78,
    escalas: tuple[float, ...] = (1.0, 1.25, 1.5, 0.85, 1.15, 1.33, 1.75, 2.0),
    offset_x: int = 0,
    offset_y: int = 0,
) -> list[AlvoTela]:
    """Encontra todas as ocorrências de um ícone na tela testando múltiplas escalas DPI."""
    import cv2  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    tpl_base = _carregar_template_bgr(nome_template)
    th0, tw0 = tpl_base.shape[:2]
    sh, sw = tela_bgr.shape[:2]

    melhor_escala = 1.0
    melhor_max = -1.0
    melhor_mapa = None
    melhor_dim = (tw0, th0)

    for esc in escalas:
        tw = max(int(round(tw0 * esc)), 8)
        th = max(int(round(th0 * esc)), 8)
        if tw >= sw or th >= sh:
            continue
        tpl = (
            tpl_base
            if esc == 1.0
            else cv2.resize(tpl_base, (tw, th), interpolation=cv2.INTER_LINEAR)
        )
        res = cv2.matchTemplate(tela_bgr, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, _ = cv2.minMaxLoc(res)
        if max_val > melhor_max:
            melhor_max = float(max_val)
            melhor_escala = esc
            melhor_mapa = res
            melhor_dim = (tw, th)
        if max_val >= 0.93 and esc == 1.0:
            break

    if melhor_mapa is None or melhor_max < limiar:
        return []

    tw, th = melhor_dim
    ys, xs = np.where(melhor_mapa >= max(limiar, melhor_max - 0.08))
    pontos_brutos = sorted(
        [(int(x), int(y), float(melhor_mapa[y, x])) for x, y in zip(xs, ys)],
        key=lambda item: item[2],
        reverse=True,
    )

    filtrados: list[AlvoTela] = []
    raio_nms = max(tw, th) * 0.8
    for x, y, score in pontos_brutos:
        cx = offset_x + x + tw // 2
        cy = offset_y + y + th // 2
        if any(
            abs(cx - existente.x) < raio_nms and abs(cy - existente.y) < raio_nms
            for existente in filtrados
        ):
            continue
        filtrados.append(
            AlvoTela(x=cx, y=cy, confianca=score, escala=melhor_escala)
        )

    filtrados.sort(key=lambda p: (p.y, p.x))
    return filtrados


def detectar_setas_verdes_lista(
    tela_bgr: Any, offset_x: int = 0, offset_y: int = 0
) -> list[AlvoTela]:
    """Detecta todos os cartões visíveis na lista de Firmas ordenados de cima para baixo."""
    achados = localizar_todos_templates(
        tela_bgr,
        "btn_seta_verde.png",
        limiar=0.76,
        offset_x=offset_x,
        offset_y=offset_y,
    )
    if len(achados) <= 1:
        return achados

    # Filtra pela coluna X dominante (todas as setas verdes ficam alinhadas verticalmente)
    xs = sorted(a.x for a in achados)
    mediana_x = xs[len(xs) // 2]
    alinhados = [a for a in achados if abs(a.x - mediana_x) <= 25]
    alinhados.sort(key=lambda a: a.y)
    return alinhados


def detectar_botao_quatro_setas(
    tela_bgr: Any, offset_x: int = 0, offset_y: int = 0
) -> AlvoTela | None:
    """Localiza o botão de 4 setas (Relocar / Demolir) na janela de detalhe da firma."""
    achados = localizar_todos_templates(
        tela_bgr,
        "btn_quatro_setas.png",
        limiar=0.74,
        offset_x=offset_x,
        offset_y=offset_y,
    )
    if not achados:
        return None
    return max(achados, key=lambda a: a.confianca)


def detectar_botoes_popup_demolicao(
    tela_bgr: Any, offset_x: int = 0, offset_y: int = 0
) -> dict[str, AlvoTela] | None:
    """Localiza o popup de Relocar/Demolir e encontra o centro exato dos botões de Demolir.

    Funciona em QUALQUER idioma (Português, Inglês, etc.), pois usa a ilustração do
    lote vazio (`popup_terreno.png`) e ainda refina o centro real das barras beges dos
    botões na metade direita do popup!
    """
    import numpy as np  # type: ignore[import-not-found]

    ancoras = localizar_todos_templates(
        tela_bgr,
        "popup_terreno.png",
        limiar=0.70,
        offset_x=offset_x,
        offset_y=offset_y,
    )
    if not ancoras:
        return None

    ancora = max(ancoras, key=lambda a: a.confianca)
    esc = ancora.escala

    # Coordenadas esperadas a partir da arte do lote vazio (medidas em pixels 1:1):
    #   Demolir Apenas Prédio: dx = -3*esc, dy = +92*esc
    #   Demolir + Vender Terreno: dx = 0, dy = +127*esc
    x_manter = int(round(ancora.x - 3 * esc))
    y_manter = int(round(ancora.y + 92 * esc))
    x_vender = int(round(ancora.x))
    y_vender = int(round(ancora.y + 127 * esc))

    # Refinamento por cor dos botões beges (R>185, G>175, 105<B<185) na coluna direita do popup
    lx = ancora.x - offset_x
    ly = ancora.y - offset_y
    sh, sw = tela_bgr.shape[:2]
    x0 = max(int(round(lx - 110 * esc)), 0)
    x1 = min(int(round(lx + 130 * esc)), sw)
    y0 = max(int(round(ly + 55 * esc)), 0)
    y1 = min(int(round(ly + 165 * esc)), sh)

    if x1 > x0 + 30 and y1 > y0 + 30:
        recorte = tela_bgr[y0:y1, x0:x1]
        b = recorte[:, :, 0].astype(np.int16)
        g = recorte[:, :, 1].astype(np.int16)
        r = recorte[:, :, 2].astype(np.int16)
        mascara_bege = (r > 185) & (g > 175) & (b > 100) & (b < 185) & (r > b + 25)
        contagem_por_linha = mascara_bege.sum(axis=1)
        linhas_botao = np.where(contagem_por_linha > int(45 * esc))[0]
        if len(linhas_botao) >= 8:
            # Separa faixas verticais de botões (topo = Manter Terreno, baixo = Vender Terreno)
            faixas: list[list[int]] = []
            for ry in linhas_botao:
                if not faixas or int(ry) - faixas[-1][-1] > max(int(8 * esc), 4):
                    faixas.append([int(ry)])
                else:
                    faixas[-1].append(int(ry))
            if len(faixas) >= 2:
                f_top, f_bot = faixas[0], faixas[1]
                cols_top = np.where(mascara_bege[f_top, :].any(axis=0))[0]
                cols_bot = np.where(mascara_bege[f_bot, :].any(axis=0))[0]
                if len(cols_top) > 10 and len(cols_bot) > 10:
                    x_manter = offset_x + x0 + int((cols_top[0] + cols_top[-1]) // 2)
                    y_manter = offset_y + y0 + int((f_top[0] + f_top[-1]) // 2)
                    x_vender = offset_x + x0 + int((cols_bot[0] + cols_bot[-1]) // 2)
                    y_vender = offset_y + y0 + int((f_bot[0] + f_bot[-1]) // 2)

    return {
        "manter_terreno": AlvoTela(x_manter, y_manter, ancora.confianca, esc),
        "vender_terreno": AlvoTela(x_vender, y_vender, ancora.confianca, esc),
    }
