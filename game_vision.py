"""Visão computacional e controle nativo Win32 para o Capitalism Lab (ZERO calibração).

Encontra a janela do Capitalism Lab em QUALQUER monitor (1ª, 2ª ou 3ª tela), traz para
frente contornando o Foreground Lock do Windows 10/11, tira screenshot em tempo real do
monitor certo e localiza visualmente todos os elementos da UI:

  - Todas as setas verdes ("Ir para firma") visíveis na lista `Empresas` (`btn_seta_verde.png`).
  - A barra de rolagem (trilho e cursor branco) da lista `Empresas` para rolagem verificada.
  - O ícone de lápis (`btn_lapis_nome.png`) e o botão de 4 setas (`btn_quatro_setas.png`) na firma.
  - O popup de Demolição (`popup_terreno.png`) e os botões de Demolir / Demolir + Vender Terreno.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

_ULTIMO_MONITOR_JOGO: dict[str, int] | None = None
_INDICE_MONITOR_CACHE: int | None = None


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


@dataclass(frozen=True)
class InfoScrollbar:
    track_x: int
    track_top: int
    track_bot: int
    thumb_top: int
    thumb_bot: int

    @property
    def thumb_mid(self) -> int:
        return (self.thumb_top + self.thumb_bot) // 2

    @property
    def thumb_altura(self) -> int:
        return max(1, self.thumb_bot - self.thumb_top + 1)

    @property
    def no_topo(self) -> bool:
        return self.thumb_top <= self.track_top + 14

    @property
    def no_fim(self) -> bool:
        return self.thumb_bot >= self.track_bot - 12


def _nome_executavel_hwnd(hwnd: int) -> str:
    if not sys.platform.startswith("win"):
        return ""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return ""
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not hproc:
            return ""
        try:
            tam = ctypes.c_ulong(512)
            buf = ctypes.create_unicode_buffer(512)
            if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(tam)):
                return buf.value.lower()
        finally:
            kernel32.CloseHandle(hproc)
    except Exception:
        return ""
    return ""


def localizar_hwnd_caplab() -> int | None:
    """Encontra o HWND da janela principal do Capitalism Lab em qualquer monitor."""
    if not sys.platform.startswith("win"):
        return None

    user32 = ctypes.windll.user32
    candidatos: list[tuple[int, int]] = []  # (prioridade, hwnd)

    class RECT(ctypes.Structure):
        _fields_ = [
            ("l", ctypes.c_long),
            ("t", ctypes.c_long),
            ("r", ctypes.c_long),
            ("b", ctypes.c_long),
        ]

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        rc = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rc))
        largura = rc.r - rc.l
        altura = rc.b - rc.t
        if not user32.IsIconic(hwnd) and (largura < 640 or altura < 480):
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        titulo = ""
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            titulo = buf.value.lower()

        if "capitalism lab" in titulo or "capmain" in titulo:
            candidatos.append((2, int(hwnd)))
            return True

        exe = _nome_executavel_hwnd(int(hwnd))
        if exe.endswith("\\capmain.exe") or exe.endswith("/capmain.exe"):
            candidatos.append((3, int(hwnd)))
        return True

    user32.EnumWindows(WNDENUMPROC(_callback), 0)
    if not candidatos:
        return None
    candidatos.sort(key=lambda item: item[0], reverse=True)
    return candidatos[0][1]


def focar_janela_caplab() -> bool:
    """Procura a janela do Capitalism Lab (em qualquer tela) e força foco contornando o Windows Lock."""
    if not sys.platform.startswith("win"):
        return False

    hwnd = localizar_hwnd_caplab()
    if hwnd is None:
        return False

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    SW_RESTORE = 9
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.2)

    fg_hwnd = user32.GetForegroundWindow()
    if fg_hwnd == hwnd:
        return True

    # Contorna o Foreground Lock do Windows 10/11 usando AttachThreadInput + pulso Alt
    fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
    cur_tid = kernel32.GetCurrentThreadId()
    anexou = False
    try:
        if fg_tid and fg_tid != cur_tid:
            anexou = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        VK_MENU = 0x12
        KEYEVENTF_KEYUP = 0x0002
        user32.keybd_event(VK_MENU, 0x38, 0, 0)
        user32.keybd_event(VK_MENU, 0x38, KEYEVENTF_KEYUP, 0)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if anexou:
            user32.AttachThreadInput(cur_tid, fg_tid, False)

    time.sleep(0.25)
    return bool(user32.GetForegroundWindow() == hwnd or localizar_hwnd_caplab() == hwnd)


def verificar_emergencia_canto_superior_esquerdo() -> None:
    """Freio de segurança: aborta se o mouse for jogado no canto superior esquerdo de QUALQUER tela."""
    if not sys.platform.startswith("win"):
        return

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    pt = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    if 0 <= pt.x <= 8 and 0 <= pt.y <= 8:
        raise KeyboardInterrupt(
            "Abortado pelo usuário (mouse movido para o canto superior esquerdo)."
        )
    if _ULTIMO_MONITOR_JOGO is not None:
        ml = _ULTIMO_MONITOR_JOGO.get("left", 0)
        mt = _ULTIMO_MONITOR_JOGO.get("top", 0)
        if ml <= pt.x <= ml + 8 and mt <= pt.y <= mt + 8:
            raise KeyboardInterrupt(
                "Abortado pelo usuário (mouse movido para o canto superior esquerdo da tela do jogo)."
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


def rolar_roda_fisico(x: int, y: int, notches: int, pausa_pos: float = 0.16) -> None:
    """Posiciona o cursor em `(x, y)` e gira a roda do mouse (`notches < 0` desce, `> 0` sobe)."""
    verificar_emergencia_canto_superior_esquerdo()
    if sys.platform.startswith("win"):
        user32 = ctypes.windll.user32
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.04)
        MOUSEEVENTF_WHEEL = 0x0800
        delta = ctypes.c_int(int(notches) * 120)
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
        time.sleep(pausa_pos)
        return

    import pyautogui  # type: ignore[import-not-found]

    pyautogui.moveTo(int(x), int(y))
    pyautogui.scroll(int(notches) * 120)
    time.sleep(pausa_pos)


def arrastar_fisico(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    passos: int = 8,
    pausa_pos: float = 0.15,
) -> None:
    """Arrasta fisicamente o botão esquerdo de `(x1, y1)` até `(x2, y2)` (usado na scrollbar)."""
    verificar_emergencia_canto_superior_esquerdo()
    if sys.platform.startswith("win"):
        user32 = ctypes.windll.user32
        MOUSEEVENTF_LEFTDOWN = 0x0002
        MOUSEEVENTF_LEFTUP = 0x0004
        user32.SetCursorPos(int(x1), int(y1))
        time.sleep(0.05)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.04)
        n = max(2, passos)
        for i in range(1, n + 1):
            xi = int(round(x1 + (x2 - x1) * (i / n)))
            yi = int(round(y1 + (y2 - y1) * (i / n)))
            user32.SetCursorPos(xi, yi)
            time.sleep(0.015)
        time.sleep(0.04)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(pausa_pos)
        return

    import pyautogui  # type: ignore[import-not-found]

    pyautogui.moveTo(int(x1), int(y1))
    pyautogui.dragTo(int(x2), int(y2), duration=0.15, button="left")
    time.sleep(pausa_pos)


def enviar_tecla(tecla: str, pausa_pos: float = 0.06) -> None:
    """Envia tecla com ScanCode de hardware (DirectInput/Win32) para o jogo reconhecer sempre."""
    verificar_emergencia_canto_superior_esquerdo()
    mapa_vk_scan = {
        "0": (0x30, 0x0B, False),
        "i": (0x49, 0x17, False),
        "home": (0x24, 0x47, True),
        "end": (0x23, 0x4F, True),
        "down": (0x28, 0x50, True),
        "up": (0x26, 0x48, True),
        "pgup": (0x21, 0x49, True),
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


def resetar_cache_monitor() -> None:
    global _INDICE_MONITOR_CACHE, _ULTIMO_MONITOR_JOGO
    _INDICE_MONITOR_CACHE = None
    _ULTIMO_MONITOR_JOGO = None


def _detectar_monitor_caplab(sct: Any) -> tuple[int, dict[str, int]]:
    """Encontra automaticamente em qual monitor (1ª, 2ª, 3ª tela...) o Capitalism Lab está aberto."""
    global _INDICE_MONITOR_CACHE, _ULTIMO_MONITOR_JOGO
    import cv2  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    monitores = sct.monitors
    if len(monitores) <= 2:
        idx = 1 if len(monitores) > 1 else 0
        _ULTIMO_MONITOR_JOGO = dict(monitores[idx])
        return idx, monitores[idx]

    # 1) Variável explícita CAPLAB_MONITOR=1 / 2 / 3
    forcado = os.environ.get("CAPLAB_MONITOR", "").strip()
    if forcado.isdigit() and 1 <= int(forcado) < len(monitores):
        idx = int(forcado)
        _INDICE_MONITOR_CACHE = idx
        _ULTIMO_MONITOR_JOGO = dict(monitores[idx])
        return idx, monitores[idx]

    # 2) Posição física real da janela HWND do Capitalism Lab (funciona mesmo se o CMD estiver na outra tela!)
    hwnd = localizar_hwnd_caplab()
    if hwnd is not None and sys.platform.startswith("win"):
        try:
            class _R(ctypes.Structure):
                _fields_ = [
                    ("l", ctypes.c_long),
                    ("t", ctypes.c_long),
                    ("r", ctypes.c_long),
                    ("b", ctypes.c_long),
                ]

            rc = _R()
            ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rc))
            cx, cy = (rc.l + rc.r) // 2, (rc.t + rc.b) // 2
            for idx in range(1, len(monitores)):
                m = monitores[idx]
                if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
                    _INDICE_MONITOR_CACHE = idx
                    _ULTIMO_MONITOR_JOGO = dict(m)
                    return idx, m

            # Maior área de interseção caso a janela cruze bordas
            melhor_idx, melhor_area = 1, -1
            for idx in range(1, len(monitores)):
                m = monitores[idx]
                ix = max(0, min(rc.r, m["left"] + m["width"]) - max(rc.l, m["left"]))
                iy = max(0, min(rc.b, m["top"] + m["height"]) - max(rc.t, m["top"]))
                area = ix * iy
                if area > melhor_area:
                    melhor_area = area
                    melhor_idx = idx
            if melhor_area > 0:
                _INDICE_MONITOR_CACHE = melhor_idx
                _ULTIMO_MONITOR_JOGO = dict(monitores[melhor_idx])
                return melhor_idx, monitores[melhor_idx]
        except Exception:
            pass

    if _INDICE_MONITOR_CACHE is not None and 1 <= _INDICE_MONITOR_CACHE < len(monitores):
        _ULTIMO_MONITOR_JOGO = dict(monitores[_INDICE_MONITOR_CACHE])
        return _INDICE_MONITOR_CACHE, monitores[_INDICE_MONITOR_CACHE]

    # 3) Varredura visual em todos os monitores procurando elementos do Capitalism Lab!
    melhor_idx = 1
    melhor_conf = -1.0
    templates_sonda = (
        "btn_seta_verde.png",
        "menu_detalhe_corp.png",
        "btn_minimap_info.png",
        "btn_icone_info.png",
        "btn_quatro_setas.png",
    )
    for idx in range(1, len(monitores)):
        m = monitores[idx]
        raw = np.array(sct.grab(m))
        bgr = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
        for tpl in templates_sonda:
            try:
                hits = localizar_todos_templates(bgr, tpl, limiar=0.72)
            except FileNotFoundError:
                continue
            if hits:
                top_c = max(h.confianca for h in hits)
                if top_c > melhor_conf:
                    melhor_conf = top_c
                    melhor_idx = idx
                if top_c >= 0.85:
                    _INDICE_MONITOR_CACHE = idx
                    _ULTIMO_MONITOR_JOGO = dict(m)
                    return idx, m

    if melhor_conf >= 0.72:
        _INDICE_MONITOR_CACHE = melhor_idx

    _ULTIMO_MONITOR_JOGO = dict(monitores[melhor_idx])
    return melhor_idx, monitores[melhor_idx]


def descrever_monitor_ativo() -> str:
    """Retorna texto amigável indicando em qual monitor o jogo foi localizado."""
    import mss  # type: ignore[import-not-found]

    with mss.mss() as sct:
        idx, mon = _detectar_monitor_caplab(sct)
        total = max(1, len(sct.monitors) - 1)
        return (
            f"Tela #{idx} de {total} "
            f"({mon['width']}x{mon['height']} em x={mon['left']}, y={mon['top']})"
        )


def capturar_tela_bgr() -> tuple[Any, int, int]:
    """Captura o monitor exato onde o Capitalism Lab está aberto em BGR numpy + offset `(left, top)`."""
    import cv2  # type: ignore[import-not-found]
    import mss  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    with mss.mss() as sct:
        _, mon = _detectar_monitor_caplab(sct)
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


def detectar_scrollbar_lista(
    tela_bgr: Any,
    setas: list[AlvoTela],
    offset_x: int = 0,
    offset_y: int = 0,
) -> InfoScrollbar | None:
    """Detecta o trilho e a barra branca da scrollbar à direita dos cartões (`dx = +287*esc`)."""
    import numpy as np  # type: ignore[import-not-found]

    if not setas:
        return None

    esc = float(setas[0].escala or 1.0)
    sh, sw = tela_bgr.shape[:2]
    lx0 = int(setas[0].x - offset_x)
    ly_first = int(setas[0].y - offset_y)
    ly_last = int(setas[-1].y - offset_y)

    tx = int(round(lx0 + 287 * esc))
    ty0 = max(0, int(round(ly_first - 84 * esc)))
    ty1 = min(sh, int(round(ly_last + 31 * esc)))
    if tx - 2 < 0 or tx + 3 > sw or ty1 <= ty0 + 20:
        return None

    strip = tela_bgr[ty0:ty1, tx - 2 : tx + 3]
    branco = (strip[:, :, 0] > 210) & (strip[:, :, 1] > 210) & (strip[:, :, 2] > 210)
    linhas = np.where(branco.sum(axis=1) >= 3)[0]
    if len(linhas) < 6:
        return None

    return InfoScrollbar(
        track_x=offset_x + tx,
        track_top=offset_y + ty0,
        track_bot=offset_y + ty1,
        thumb_top=offset_y + ty0 + int(linhas[0]),
        thumb_bot=offset_y + ty0 + int(linhas[-1]),
    )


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
