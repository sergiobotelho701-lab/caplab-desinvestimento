"""Testes da leitura OCR de nomes de firmas, trava dupla (lista + janela) e 2º monitor."""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

import batch_demolisher
from game_vision import AlvoTela, detectar_scrollbar_lista
from name_matcher import (
    encontrar_alvo_por_nome,
    pontuar_equivalencia_firma,
    reparar_tokens_numericos_ocr,
)


def test_reparo_tokens_numericos_ocr() -> None:
    assert reparar_tokens_numericos_ocr("Easy S.A. Cafeteria 01l (Lambs Grove)") == (
        "Easy S.A. Cafeteria 011 (Lambs Grove)"
    )
    assert reparar_tokens_numericos_ocr("Easy S.A. Concessionaria Q06 (Mineral)") == (
        "Easy S.A. Concessionaria 006 (Mineral)"
    )
    assert reparar_tokens_numericos_ocr("DepartmentStore0o1（Istanbul）") == (
        "DepartmentStore001(Istanbul)"
    )


def test_trava_rejeita_firmas_erradas_mesma_cidade_ou_numero_vizinho() -> None:
    # Casos reais do bug relatado: Shopping / Empresa de Internet / Fábrica JAMAIS podem casar com Poço ou Prédio comercial
    assert (
        pontuar_equivalencia_firma(
            "Easy S.A. Shopping 001 (Galeshore)",
            "Easy S.A. Poço de petróleo 001 (Galeshore)",
            corporacao="Easy S.A.",
        )
        == 0.0
    )
    assert (
        pontuar_equivalencia_firma(
            "Easy S.A. Empresa de Internet 006 (Bement) (Merger 02)",
            "Easy S.A. Prédio comercial 006 (Bement) (Merger 02)",
            corporacao="Easy S.A.",
        )
        == 0.0
    )
    assert (
        pontuar_equivalencia_firma(
            "Easy S.A. Fábrica 001 (Galeshore)",
            "Easy S.A. Poço de petróleo 001 (Galeshore)",
            corporacao="Easy S.A.",
        )
        == 0.0
    )
    # Número vizinho (006 vs 005) JAMAIS pode casar
    assert (
        pontuar_equivalencia_firma(
            "Easy S.A. Predio comercial 006 (Bement) (Merger 02)",
            "Easy S.A. Prédio comercial 005 (Bement) (Merger 02)",
            corporacao="Easy S.A.",
        )
        == 0.0
    )
    # Cidade diferente JAMAIS pode casar
    assert (
        pontuar_equivalencia_firma(
            "Easy S.A. Predio comercial 005 (Bement)",
            "Easy S.A. Prédio comercial 005 (Fall River Mills)",
            corporacao="Easy S.A.",
        )
        == 0.0
    )
    # Corporação rival JAMAIS pode casar quando exigir_corporacao=True
    assert (
        pontuar_equivalencia_firma(
            "Compass Point Cafeteria 012 (Graysville)",
            "Easy S.A. Cafeteria 012 (Graysville)",
            corporacao="Easy S.A.",
            exigir_corporacao=True,
        )
        == 0.0
    )


def test_trava_aceita_nomes_reais_com_acentos_truncados_e_barra_inferior() -> None:
    alvos = [
        {"id": "10", "nome": "Easy S.A. Prédio comercial 006 (Bement) (Merger 02)"},
        {"id": "11", "nome": "Easy S.A. Prédio comercial 005 (Fall River Mills) (Me"},
        {"id": "12", "nome": "Easy S.A. Poço de petróleo 001 (Galeshore)"},
    ]
    achado, sc = encontrar_alvo_por_nome(
        "Easy S.A. Predio comercial 005 (Fall River Mills) (Me",
        alvos,
        corporacao="Easy S.A.",
    )
    assert achado is not None and achado["id"] == "11" and sc >= 0.95

    achado2, sc2 = encontrar_alvo_por_nome(
        "Easy SA Poco de petroleo 00l (Galeshore)",
        alvos,
        corporacao="Easy S.A.",
    )
    assert achado2 is not None and achado2["id"] == "12" and sc2 >= 0.95

    # Na Trava 2 (barra inferior da janela da firma), o jogo pode omitir o prefixo "Easy S.A."
    sc_janela = pontuar_equivalencia_firma(
        "Poco de petroleo 001 (Galeshore)",
        "Easy S.A. Poço de petróleo 001 (Galeshore)",
        corporacao="Easy S.A.",
        exigir_corporacao=False,
    )
    assert sc_janela >= 0.95


def test_detectar_scrollbar_com_offset_segundo_monitor() -> None:
    tela = np.zeros((1080, 1920, 3), dtype=np.uint8)
    # Desenha 7 posições de setas em x=488 e cursor branco da scrollbar em x=488+287=775, y=280..325
    setas = [AlvoTela(x=1920 + 488, y=307 + 113 * k, confianca=1.0, escala=1.0) for k in range(7)]
    cv2.rectangle(tela, (773, 280), (777, 325), (245, 245, 245), -1)

    sb = detectar_scrollbar_lista(tela, setas, offset_x=1920, offset_y=0)
    assert sb is not None
    assert sb.track_x == 1920 + 775
    assert sb.thumb_top == 280
    assert sb.thumb_bot == 325
    assert not sb.no_topo
    assert not sb.no_fim


def test_demolicao_visual_segundo_monitor_bloqueia_janela_errada_e_demole_certa(
    monkeypatch: Any,
) -> None:
    """Simula fluxo completo na 2ª tela (offset_x=1920):
    - Página 1 tem Shopping e Empresa de Internet (NÃO estão na fila -> rola sem clicar!).
    - Página 2 tem o alvo, mas na 1ª tentativa a janela aberta mostra 'Shopping 001 (Galeshore)' -> TRAVA 2 BLOQUEIA!
    - Na tentativa seguinte a janela aberta confirma 'Poco de petroleo 001 (Galeshore)' -> DEMOLE!
    """
    ox, oy = 1920, 0
    setas_fake = [AlvoTela(x=ox + 488, y=307 + 113 * k, confianca=0.99, escala=1.0) for k in range(3)]
    tela_dummy = np.zeros((1080, 1920, 3), dtype=np.uint8)
    # Barra branca no topo para _ir_para_topo_lista ver que já está no topo
    cv2.rectangle(tela_dummy, (773, 226), (777, 270), (245, 245, 245), -1)

    pagina = {"idx": 0}
    aberturas_janela = {"cont": 0}
    cliques: list[tuple[int, int]] = []
    teclas: list[str] = []

    paginas_cartoes = [
        [
            "Easy S.A. Shopping 001 (Galeshore)",
            "Easy S.A. Empresa de Internet 001 (Bement)",
            "Easy S.A. Fabrica 019 (Galeshore)",
        ],
        [
            "Easy S.A. Cafeteria 010 (Greenevers)",
            "Easy S.A. Poco de petroleo 001 (Galeshore)",
            "Easy S.A. Loja de varejo 002 (Mineral)",
        ],
    ]

    monkeypatch.setattr(batch_demolisher, "obter_motor_ocr", lambda: object())
    monkeypatch.setattr(batch_demolisher, "resetar_cache_monitor", lambda: None)
    monkeypatch.setattr(batch_demolisher, "descrever_monitor_ativo", lambda: "Tela #2 de 2 (1920x1080 em x=1920, y=0)")
    monkeypatch.setattr(batch_demolisher, "focar_janela_caplab", lambda: True)
    monkeypatch.setattr(batch_demolisher, "capturar_tela_bgr", lambda: (tela_dummy, ox, oy))
    monkeypatch.setattr(batch_demolisher, "reabrir_lista_firmas", lambda output_fn=print: setas_fake)
    monkeypatch.setattr(batch_demolisher, "detectar_setas_verdes_lista", lambda t, x=0, y=0: setas_fake)

    def _ler_cartoes_fake(tela: Any, setas: list[AlvoTela], offset_x: int = 0, offset_y: int = 0) -> list[tuple[AlvoTela, str, float]]:
        nomes = paginas_cartoes[pagina["idx"]]
        return [(setas[i], nomes[i], 0.99) for i in range(len(setas))]

    monkeypatch.setattr(batch_demolisher, "ler_nomes_cartoes_lista", _ler_cartoes_fake)

    def _rolar_fake(x: int, y: int, notches: int, pausa_pos: float = 0.0) -> None:
        if notches < 0 and pagina["idx"] < len(paginas_cartoes) - 1:
            pagina["idx"] += 1

    monkeypatch.setattr(batch_demolisher, "rolar_roda_fisico", _rolar_fake)
    monkeypatch.setattr(batch_demolisher, "mover_fisico", lambda x, y: None)
    monkeypatch.setattr(batch_demolisher, "arrastar_fisico", lambda *a, **kw: None)
    monkeypatch.setattr(batch_demolisher, "clicar_fisico", lambda x, y, pausa_pos=0.0: cliques.append((x, y)))
    monkeypatch.setattr(batch_demolisher, "enviar_tecla", lambda t, pausa_pos=0.0: teclas.append(t))
    monkeypatch.setattr(
        batch_demolisher,
        "_aguardar_quatro_setas",
        lambda timeout=3.0: AlvoTela(x=ox + 698, y=53, confianca=0.99),
    )

    def _ler_janela_fake(tela: Any, offset_x: int = 0, offset_y: int = 0) -> tuple[str, float]:
        aberturas_janela["cont"] += 1
        if aberturas_janela["cont"] == 1:
            # Simula clique que abriu firma errada -> Trava 2 TEM QUE BLOQUEAR!
            return "Shopping 001 (Galeshore)", 0.98
        return "Poco de petroleo 001 (Galeshore)", 0.99

    monkeypatch.setattr(batch_demolisher, "ler_nome_janela_firma_aberta", _ler_janela_fake)
    monkeypatch.setattr(
        batch_demolisher,
        "_aguardar_popup_demolicao",
        lambda timeout=3.0: {
            "vender_terreno": AlvoTela(x=ox + 650, y=315, confianca=0.99),
            "manter_terreno": AlvoTela(x=ox + 650, y=280, confianca=0.99),
        },
    )

    logs: list[str] = []
    fila = {
        "corporacao": "Easy S.A.",
        "modo_demolicao": "vender_terreno",
        "alvos": [{"id": "384", "nome": "Easy S.A. Poço de petróleo 001 (Galeshore)"}],
    }
    res = batch_demolisher.executar_demolicao_visual(
        fila=fila,
        output_fn=logs.append,
        input_fn=lambda _: "s",
    )

    assert len(res) == 1
    assert res[0]["status"] == "demolida"
    assert any("BLOQUEADO PELA TRAVA 2" in linha for linha in logs)
    # Todos os cliques ocorreram no 2º monitor (x >= 1920) e apenas na seta do cartão #1 (y = 307 + 113 = 420)
    assert all(cx >= 1920 for cx, _ in cliques)
    # O botão de demolir (ox+650, 315) foi clicado EXATAMENTE 1 vez (só quando a Trava 2 aprovou!)
    assert cliques.count((ox + 650, 315)) == 1
    assert "esc" in teclas
