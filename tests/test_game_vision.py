"""Testes unitários da visão computacional zero-calibração (`game_vision.py`)."""

from __future__ import annotations

import cv2
import numpy as np

from game_vision import (
    ASSETS_DIR,
    detectar_botao_quatro_setas,
    detectar_botoes_popup_demolicao,
    detectar_setas_verdes_lista,
)


def test_detectar_setas_verdes_em_multiplas_escalas() -> None:
    tpl = cv2.imread(str(ASSETS_DIR / "btn_seta_verde.png"))
    assert tpl is not None
    tela = np.full((800, 1400, 3), 40, dtype=np.uint8)
    th, tw = tpl.shape[:2]
    for i in range(4):
        y = 200 + i * 113
        tela[y : y + th, 900 : 900 + tw] = tpl

    achados = detectar_setas_verdes_lista(tela)
    assert len(achados) == 4
    assert [a.y for a in achados] == [200 + i * 113 + th // 2 for i in range(4)]

    # Simula monitor com DPI 125%
    tela_125 = cv2.resize(tela, (int(1400 * 1.25), int(800 * 1.25)))
    achados_125 = detectar_setas_verdes_lista(tela_125)
    assert len(achados_125) == 4


def test_detectar_quatro_setas_e_popup() -> None:
    tpl_4 = cv2.imread(str(ASSETS_DIR / "btn_quatro_setas.png"))
    tpl_pop = cv2.imread(str(ASSETS_DIR / "popup_terreno.png"))
    assert tpl_4 is not None and tpl_pop is not None

    tela = np.full((600, 1000, 3), 30, dtype=np.uint8)
    h4, w4 = tpl_4.shape[:2]
    tela[40 : 40 + h4, 680 : 680 + w4] = tpl_4

    hp, wp = tpl_pop.shape[:2]
    tela[160 : 160 + hp, 590 : 590 + wp] = tpl_pop

    b4 = detectar_botao_quatro_setas(tela)
    assert b4 is not None
    assert abs(b4.x - (680 + w4 // 2)) <= 2

    pop = detectar_botoes_popup_demolicao(tela)
    assert pop is not None
    assert pop["vender_terreno"].y > pop["manter_terreno"].y
