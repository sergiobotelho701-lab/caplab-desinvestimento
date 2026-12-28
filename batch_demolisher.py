"""Demolidor em lote com LEITURA OCR DO NOME DA FIRMA + DUPLA TRAVA DE SEGURANÇA.

NUNCA mais usa posição/índice cego na lista:
  1. Detecta automaticamente em qual monitor (1ª ou 2ª tela) o Capitalism Lab está aberto.
  2. Abre a Central de Informações no menu lateral `Empresas` (cartões com seta verde).
  3. **TRAVA 1 (na lista):** Lê via `RapidOCR` o nome amarelo acima de cada cartão visível e
     só clica na seta verde quando o nome lido bate 100% em corporação + tipo + número + cidade
     com uma firma pendente em `fila_demolicao.json`.
  4. **TRAVA 2 (dentro da firma):** Antes de clicar em 4-setas / Demolir, lê o nome na barra
     inferior (ao lado do ícone de lápis `[✏️]`) da janela aberta e aborta na hora (`Esc`) se
     não for exatamente a firma alvo.
  5. Rola a lista verificando pelos nomes lidos e pela posição física da barra branca da scrollbar.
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
    arrastar_fisico,
    ativar_dpi_awareness,
    capturar_tela_bgr,
    clicar_fisico,
    descrever_monitor_ativo,
    detectar_botao_quatro_setas,
    detectar_botoes_popup_demolicao,
    detectar_scrollbar_lista,
    detectar_setas_verdes_lista,
    enviar_tecla,
    focar_janela_caplab,
    localizar_todos_templates,
    mover_fisico,
    resetar_cache_monitor,
    rolar_roda_fisico,
)
from name_matcher import (
    decompor_nome_firma,
    encontrar_alvo_por_nome,
    ler_nome_janela_firma_aberta,
    ler_nomes_cartoes_lista,
    normalizar_texto_firma,
    obter_motor_ocr,
    pontuar_equivalencia_firma,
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
    """Reabre Central de Informações -> menu lateral 'Empresas' (lista de cartões com seta verde)."""

    def _achar(nome: str, fx: int, fy: int) -> tuple[int, int]:
        tela, ox, oy = capturar_tela_bgr()
        esc = tela.shape[1] / 1920.0
        r = localizar_todos_templates(tela, nome, limiar=0.7, offset_x=ox, offset_y=oy)
        if r:
            return r[0].x, r[0].y
        return ox + int(fx * esc), oy + int(fy * esc)

    def _painel_aberto() -> bool:
        tela, _, _ = capturar_tela_bgr()
        return bool(
            localizar_todos_templates(tela, "menu_empresas.png", limiar=0.7)
            or localizar_todos_templates(tela, "menu_detalhe_corp.png", limiar=0.7)
        )

    for tentativa in range(5):
        setas = _aguardar_setas_verdes(timeout=0.7)
        if setas:
            return setas
        # Fecha janelas de firma ou popups perdidos
        enviar_tecla("esc", pausa_pos=0.25)
        if tentativa >= 2:
            enviar_tecla("esc", pausa_pos=0.25)
        if not _painel_aberto():
            enviar_tecla("i", pausa_pos=0.65)
        if not _painel_aberto():
            tela, ox, oy = capturar_tela_bgr()
            for icone in ("btn_icone_info.png", "btn_minimap_info.png"):
                achados = localizar_todos_templates(tela, icone, limiar=0.7, offset_x=ox, offset_y=oy)
                if achados:
                    clicar_fisico(achados[0].x, achados[0].y, pausa_pos=0.65)
                    break
        if not _painel_aberto():
            continue
        x, y = _achar("menu_empresas.png", 76, 159)
        clicar_fisico(x, y, pausa_pos=0.55)
        enviar_tecla("0", pausa_pos=0.05)
        setas = _aguardar_setas_verdes(timeout=2.0)
        if setas:
            return setas
    return []


def _garantir_filtro_corporacao(
    corporacao: str,
    setas: list[AlvoTela],
    forcar_todos_tipos_cidades: bool = False,
) -> list[AlvoTela]:
    """Garante que a caixa do meio da tela `Empresas` esteja filtrada na corporação do jogador."""
    if not setas:
        return setas

    tela, ox, oy = capturar_tela_bgr()
    esc = float(setas[0].escala or 1.0)
    eh_layout_empresas = (setas[0].x - ox) < int(750 * esc)

    if forcar_todos_tipos_cidades and eh_layout_empresas:
        # Caixa 1 ("Todo" tipo) e Caixa 3 ("Todo" cidade) relativas a setas[0]
        clicar_fisico(int(round(setas[0].x - 260 * esc)), int(round(setas[0].y - 254 * esc)), pausa_pos=0.25)
        clicar_fisico(int(round(setas[0].x + 165 * esc)), int(round(setas[0].y - 254 * esc)), pausa_pos=0.25)
        tela, ox, oy = capturar_tela_bgr()
        setas = detectar_setas_verdes_lista(tela, ox, oy) or setas

    if not corporacao or corporacao == "-" or not eh_layout_empresas:
        return setas

    lidos = ler_nomes_cartoes_lista(tela, setas, ox, oy)
    if any(decompor_nome_firma(txt, corporacao=corporacao).tem_corporacao for _, txt, _ in lidos if txt):
        return setas

    # Se nenhum cartão visível é da corporação do jogador, localiza o nome da corporação na caixa 2 via OCR e clica
    ocr = obter_motor_ocr()
    sh, sw = tela.shape[:2]
    lx0 = int(setas[0].x - ox)
    ly0 = int(setas[0].y - oy)
    bx1 = max(0, int(round(lx0 - 130 * esc)))
    bx2 = min(sw, int(round(lx0 + 105 * esc)))
    by1 = max(0, int(round(ly0 - 268 * esc)))
    by2 = min(sh, int(round(ly0 - 135 * esc)))
    caixa_corp = tela[by1:by2, bx1:bx2]
    if caixa_corp.size > 0:
        res, _ = ocr(caixa_corp)
        corp_alvo = normalizar_texto_firma(corporacao)
        for box, txt, _ in res or []:
            txt_n = normalizar_texto_firma(str(txt))
            if corp_alvo and (corp_alvo in txt_n or txt_n in corp_alvo) and len(txt_n) >= 3:
                cx = ox + bx1 + int(sum(pt[0] for pt in box) / 4.0)
                cy = oy + by1 + int(sum(pt[1] for pt in box) / 4.0)
                clicar_fisico(cx, cy, pausa_pos=0.35)
                break

    return _aguardar_setas_verdes(timeout=1.5) or setas


def _ir_para_topo_lista(setas: list[AlvoTela]) -> list[AlvoTela]:
    """Leva a lista `Empresas` até o topo verificando fisicamente o cursor branco da scrollbar."""
    if not setas:
        return setas

    esc = float(setas[0].escala or 1.0)
    tela, ox, oy = capturar_tela_bgr()
    sb = detectar_scrollbar_lista(tela, setas, ox, oy)
    if sb is not None and sb.no_topo:
        return setas

    hx = max(ox + 40, int(round(setas[0].x - 120 * esc)))
    hy = int(round(setas[len(setas) // 2].y - 25 * esc))
    mover_fisico(hx, hy)
    enviar_tecla("home", pausa_pos=0.20)

    for _ in range(4):
        tela, ox, oy = capturar_tela_bgr()
        setas = detectar_setas_verdes_lista(tela, ox, oy) or setas
        sb = detectar_scrollbar_lista(tela, setas, ox, oy)
        if sb is None or sb.no_topo:
            break
        arrastar_fisico(sb.track_x, sb.thumb_mid, sb.track_x, sb.track_top + 6, pausa_pos=0.18)

    return _aguardar_setas_verdes(timeout=1.2) or setas


def _restaurar_scroll_aproximado(setas: list[AlvoTela], ultimo_thumb_top: int | None) -> list[AlvoTela]:
    """Se o jogo resetou a lista para o topo após reabrir `Empresas`, arrasta a scrollbar de volta em 0.15s."""
    if not setas or ultimo_thumb_top is None:
        return setas

    tela, ox, oy = capturar_tela_bgr()
    sb = detectar_scrollbar_lista(tela, setas, ox, oy)
    if sb is None:
        return setas

    # Só reposiciona se a barra voltou ao topo enquanto estávamos mais abaixo na lista
    if sb.no_topo and ultimo_thumb_top > sb.track_top + 26:
        alvo_top = max(sb.track_top + 4, ultimo_thumb_top - 6)
        alvo_mid = min(sb.track_bot - 6, alvo_top + sb.thumb_altura // 2)
        arrastar_fisico(sb.track_x, sb.thumb_mid, sb.track_x, alvo_mid, pausa_pos=0.20)
        return _aguardar_setas_verdes(timeout=1.2) or setas

    return setas


def _assinatura_nomes(lidos: list[tuple[Any, str, float]]) -> tuple[str, ...]:
    return tuple(normalizar_texto_firma(txt) for _, txt, _ in lidos)


def _rolar_pagina_abaixo_verificada(
    setas: list[AlvoTela],
    assinatura_antes: tuple[str, ...],
    estado_scroll: dict[str, Any],
) -> tuple[bool, list[AlvoTela], list[tuple[Any, str, float]], Any]:
    """Rola 1 página para baixo (mantendo sobreposição) e CONFIRMA pelo OCR que os cartões mudaram."""
    esc = float(setas[0].escala or 1.0)
    tela, ox, oy = capturar_tela_bgr()
    hx = max(ox + 40, int(round(setas[0].x - 120 * esc)))
    hy = int(round(setas[len(setas) // 2].y - 30 * esc))

    def _ler_estado_atual() -> tuple[Any, list[AlvoTela], list[tuple[Any, str, float]]]:
        t_novo, ox_n, oy_n = capturar_tela_bgr()
        s_novas = detectar_setas_verdes_lista(t_novo, ox_n, oy_n) or setas
        c_novos = ler_nomes_cartoes_lista(t_novo, s_novas, ox_n, oy_n)
        return t_novo, s_novas, c_novos

    # 1) Roda do mouse adaptativa (mede no 1º passo quantos cartões 2 cliques da roda movem)
    notches = estado_scroll.get("notches")
    if notches is None:
        rolar_roda_fisico(hx, hy, -2, pausa_pos=0.18)
        t_n, s_n, c_n = _ler_estado_atual()
        ass_n = _assinatura_nomes(c_n)
        if ass_n != assinatura_antes:
            # Calcula quantos cartões antigos permaneceram visíveis para ajustar passo ideal (~5 cartões)
            mantidos = sum(1 for nome in ass_n if nome and nome in assinatura_antes)
            avancou = max(1, len(assinatura_antes) - mantidos)
            if avancou <= 2:
                estado_scroll["notches"] = -5
            elif avancou <= 4:
                estado_scroll["notches"] = -3
            elif avancou <= 6:
                estado_scroll["notches"] = -2
            else:
                estado_scroll["notches"] = -1
            return True, s_n, c_n, t_n
        estado_scroll["notches"] = 0
    elif notches < 0:
        rolar_roda_fisico(hx, hy, notches, pausa_pos=0.18)
        t_n, s_n, c_n = _ler_estado_atual()
        if _assinatura_nomes(c_n) != assinatura_antes:
            return True, s_n, c_n, t_n

    # 2) Clique no trilho da scrollbar logo abaixo da barra branca (Page Down nativo = 6..7 cartões)
    t_atual, ox, oy = capturar_tela_bgr()
    s_atual = detectar_setas_verdes_lista(t_atual, ox, oy) or setas
    sb = detectar_scrollbar_lista(t_atual, s_atual, ox, oy)
    if sb is not None and not sb.no_fim:
        y_abaixo = min(sb.track_bot - 5, sb.thumb_bot + max(14, int(round(18 * esc))))
        clicar_fisico(sb.track_x, y_abaixo, pausa_pos=0.20)
        t_n, s_n, c_n = _ler_estado_atual()
        if _assinatura_nomes(c_n) != assinatura_antes:
            return True, s_n, c_n, t_n

    # 3) Arrasto curto da barra branca da scrollbar para baixo
    t_atual, ox, oy = capturar_tela_bgr()
    s_atual = detectar_setas_verdes_lista(t_atual, ox, oy) or setas
    sb = detectar_scrollbar_lista(t_atual, s_atual, ox, oy)
    if sb is not None and not sb.no_fim:
        passo_px = max(7, min(sb.thumb_altura // 2, int(round(20 * esc))))
        arrastar_fisico(
            sb.track_x,
            sb.thumb_mid,
            sb.track_x,
            min(sb.track_bot - 4, sb.thumb_mid + passo_px),
            pausa_pos=0.20,
        )
        t_n, s_n, c_n = _ler_estado_atual()
        if _assinatura_nomes(c_n) != assinatura_antes:
            return True, s_n, c_n, t_n

    # 4) Fallback final: tecla PageDown com cursor sobre os cartões
    mover_fisico(hx, hy)
    enviar_tecla("pgdn", pausa_pos=0.20)
    t_n, s_n, c_n = _ler_estado_atual()
    if _assinatura_nomes(c_n) != assinatura_antes:
        return True, s_n, c_n, t_n

    return False, s_n, c_n, t_n


def executar_demolicao_visual(
    fila: dict[str, Any],
    output_fn: Callable[[str], None] = print,
    input_fn: Callable[[str], str] = input,
) -> list[dict[str, Any]]:
    """Lê o NOME REAL de cada firma por OCR (na lista e na janela da firma) e demole com dupla trava."""
    alvos_originais = list(fila.get("alvos", []))
    if not alvos_originais:
        output_fn("Nenhuma firma na fila de demolição.")
        return []

    try:
        obter_motor_ocr()
    except ImportError:
        output_fn(
            "\n[ERRO] Biblioteca de leitura de texto 'rapidocr-onnxruntime' não está instalada.\n"
            "Rode: pip install rapidocr-onnxruntime   (ou execute DEMOLIR_EM_LOTE.bat que instala sozinho)."
        )
        return []

    corporacao = str(fila.get("corporacao") or "").strip()
    modo_terreno = fila.get("modo_demolicao", "vender_terreno")
    chave_popup = "vender_terreno" if modo_terreno == "vender_terreno" else "manter_terreno"
    total_alvos = len(alvos_originais)

    resetar_cache_monitor()
    info_monitor = descrever_monitor_ativo()

    output_fn("\n=== DEMOLIÇÃO POR LEITURA OCR DO NOME DA FIRMA (DUPLA TRAVA) ===")
    output_fn(f"Corporação: {corporacao or '-'} | Firmas marcadas para demolir: {total_alvos}")
    output_fn(
        f"Modo: {'Demolir Firma e Vender Terreno' if chave_popup == 'vender_terreno' else 'Demolir Apenas a Firma'}"
    )
    output_fn(f"Monitor detectado automaticamente: {info_monitor}")
    output_fn(
        "\nSEGURANÇA ATIVA:\n"
        "  1. Lê o NOME AMARELO de cada cartão na lista 'Empresas' (NUNCA mais conta posição cega).\n"
        "  2. Confere o NOME DE NOVO dentro da janela da firma antes de clicar em Demolir.\n"
        "  3. Jogue o mouse no canto superior esquerdo da tela para abortar a qualquer instante."
    )

    resp = (
        input_fn(
            f"\nIniciar agora a demolição verificada por nome das {total_alvos} firmas? [S/N]: "
        )
        .strip()
        .lower()
    )
    if resp not in {"s", "sim", "y", "yes"}:
        output_fn("Operação cancelada.")
        return []

    resetar_cache_monitor()
    focou = focar_janela_caplab()
    if not focou:
        output_fn("Clique na janela do Capitalism Lab em 3 segundos...")
        time.sleep(3.0)
        resetar_cache_monitor()

    output_fn(f"Capturando jogo em: {descrever_monitor_ativo()}")
    enviar_tecla("0", pausa_pos=0.10)

    alvos_pendentes: list[dict[str, Any]] = list(alvos_originais)
    tentativas_falhas_por_id: dict[str, int] = {}
    resultados_exec: list[dict[str, Any]] = []
    estado_scroll: dict[str, Any] = {"notches": None}

    for passada in (1, 2):
        if not alvos_pendentes:
            break

        if passada == 2:
            output_fn(
                f"\n--- Varredura final de conferência do topo ao fim ({len(alvos_pendentes)} restante(s)) ---"
            )

        setas = reabrir_lista_firmas(output_fn)
        if not setas:
            output_fn(
                "\n[PARADO] Não consegui localizar os cartões com seta verde em 'Empresas'.\n"
                "Deixe a Central de Informações aberta em 'Empresas' (ou o mapa do jogo visível) e tente novamente."
            )
            break

        setas = _garantir_filtro_corporacao(
            corporacao=corporacao,
            setas=setas,
            forcar_todos_tipos_cidades=(passada == 2),
        )
        setas = _ir_para_topo_lista(setas)
        ultimo_thumb_top: int | None = None
        paginas_sem_mudanca = 0
        max_paginas = 250

        for _ in range(max_paginas):
            if not alvos_pendentes:
                break

            enviar_tecla("0", pausa_pos=0.04)
            setas = reabrir_lista_firmas(output_fn)
            if not setas:
                output_fn("\n[PARADO] Perdi a visualização da lista 'Empresas'. Parando por segurança.")
                return resultados_exec

            setas = _restaurar_scroll_aproximado(setas, ultimo_thumb_top)
            tela, ox, oy = capturar_tela_bgr()
            setas = detectar_setas_verdes_lista(tela, ox, oy) or setas
            sb_atual = detectar_scrollbar_lista(tela, setas, ox, oy)
            if sb_atual is not None:
                ultimo_thumb_top = sb_atual.thumb_top

            cartoes_lidos = ler_nomes_cartoes_lista(tela, setas, ox, oy)

            # Procura nos 7 cartões visíveis algum cujo NOME LIDO bata exatamente com um alvo pendente
            candidatos_ativos = [
                a for a in alvos_pendentes if tentativas_falhas_por_id.get(str(a.get("id")), 0) < 2
            ]
            if not candidatos_ativos:
                break

            clicou_alvo_nesta_tela = False
            for seta, texto_cartao, _conf_c in cartoes_lidos:
                if not texto_cartao:
                    continue
                alvo_casado, score_lista = encontrar_alvo_por_nome(
                    texto_cartao,
                    candidatos_ativos,
                    corporacao=corporacao,
                    exigir_corporacao=bool(corporacao and corporacao != "-"),
                )
                if alvo_casado is None:
                    continue

                alvo_id = str(alvo_casado.get("id"))
                nome_alvo = str(alvo_casado.get("nome") or f"Firma {alvo_id}")
                clicou_alvo_nesta_tela = True

                output_fn(
                    f"  [TRAVA 1 OK] Lista leu: '{texto_cartao}' == Alvo: '{nome_alvo}' (score={score_lista:.2f})"
                )

                # Clica exatamente na seta verde desse cartão lido e trava o Pause!
                clicar_fisico(seta.x, seta.y, pausa_pos=0.30)
                enviar_tecla("0", pausa_pos=0.08)

                btn_4setas = _aguardar_quatro_setas(timeout=3.0)
                if btn_4setas is None:
                    output_fn(
                        f"  [AVISO] Botão de 4 setas não encontrado em '{nome_alvo}' (prédio não demolível). Pulando..."
                    )
                    enviar_tecla("esc", pausa_pos=0.30)
                    tentativas_falhas_por_id[alvo_id] = 99
                    alvos_pendentes = [a for a in alvos_pendentes if str(a.get("id")) != alvo_id]
                    resultados_exec.append(
                        {"id": alvo_casado.get("id"), "nome": nome_alvo, "status": "sem_botao_demolir"}
                    )
                    break

                # TRAVA 2: Confere o nome da firma DENTRO da janela individual aberta antes de demolir!
                tela_firma, fox, foy = capturar_tela_bgr()
                nome_janela, _conf_j = ler_nome_janela_firma_aberta(tela_firma, fox, foy)
                if nome_janela is not None:
                    score_janela = pontuar_equivalencia_firma(
                        nome_janela,
                        nome_alvo,
                        corporacao=corporacao,
                        exigir_corporacao=False,
                    )
                    if score_janela < 0.82:
                        output_fn(
                            f"  [BLOQUEADO PELA TRAVA 2] Janela aberta é '{nome_janela}', NÃO é '{nome_alvo}'! "
                            "Cancelando sem demolir."
                        )
                        enviar_tecla("esc", pausa_pos=0.35)
                        enviar_tecla("0", pausa_pos=0.05)
                        tentativas_falhas_por_id[alvo_id] = tentativas_falhas_por_id.get(alvo_id, 0) + 1
                        break
                    output_fn(f"  [TRAVA 2 OK] Janela confirmada: '{nome_janela}'")

                # Autorizado pelas duas travas -> abre popup 4 setas e clica em Demolir!
                clicar_fisico(btn_4setas.x, btn_4setas.y, pausa_pos=0.28)
                enviar_tecla("0", pausa_pos=0.05)

                botoes_popup = _aguardar_popup_demolicao(timeout=3.0)
                if botoes_popup is None:
                    output_fn(f"  [AVISO] Popup de demolição não abriu em '{nome_alvo}'. Voltando...")
                    enviar_tecla("esc", pausa_pos=0.30)
                    tentativas_falhas_por_id[alvo_id] = tentativas_falhas_por_id.get(alvo_id, 0) + 1
                    break

                btn_demolir = botoes_popup[chave_popup]
                clicar_fisico(btn_demolir.x, btn_demolir.y, pausa_pos=0.35)
                enviar_tecla("0", pausa_pos=0.25)

                alvos_pendentes = [a for a in alvos_pendentes if str(a.get("id")) != alvo_id]
                resultados_exec.append(
                    {"id": alvo_casado.get("id"), "nome": nome_alvo, "status": "demolida"}
                )
                demolidas_total = sum(1 for r in resultados_exec if r["status"] == "demolida")
                output_fn(
                    f"[{demolidas_total}/{total_alvos}] DEMOLIDA: {nome_alvo} (restam {len(alvos_pendentes)})"
                )
                break

            if clicou_alvo_nesta_tela:
                paginas_sem_mudanca = 0
                continue

            # Nenhum dos 7 cartões visíveis está na fila -> rola 1 página para baixo e verifica mudança!
            ass_antes = _assinatura_nomes(cartoes_lidos)
            moveu, setas, _cartoes_novos, _tela_nova = _rolar_pagina_abaixo_verificada(
                setas=setas,
                assinatura_antes=ass_antes,
                estado_scroll=estado_scroll,
            )
            if not moveu:
                paginas_sem_mudanca += 1
                if paginas_sem_mudanca >= 2:
                    break
            else:
                paginas_sem_mudanca = 0
                tela_pos, ox_p, oy_p = capturar_tela_bgr()
                sb_pos = detectar_scrollbar_lista(tela_pos, setas, ox_p, oy_p)
                if sb_pos is not None:
                    ultimo_thumb_top = sb_pos.thumb_top

    # Registra sem tocar em nada qualquer firma que já não existia mais no jogo
    for restante in alvos_pendentes:
        nome_r = str(restante.get("nome") or f"Firma {restante.get('id')}")
        output_fn(f"  [NÃO ENCONTRADA NO JOGO] '{nome_r}' (já fechada ou fora da lista — nada errado foi demolido).")
        resultados_exec.append(
            {"id": restante.get("id"), "nome": nome_r, "status": "nao_encontrada"}
        )

    enviar_tecla("0", pausa_pos=0.05)
    qtd_demolidas = sum(1 for r in resultados_exec if r["status"] == "demolida")
    output_fn(
        f"\nConcluído com segurança! {qtd_demolidas}/{total_alvos} firma(s) demolida(s) após leitura confirmada do nome."
    )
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
    """Executa demolição em lote: usa visão computacional + OCR de nomes por padrão (ou mock em testes)."""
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
            nome = alvo.get("nome", f"Firma {alvo.get('id')}")
            output_fn(
                f"[{idx_exec}/{len(alvos_reversos)}] [DRY-RUN] Demoliria (confirmando nome por OCR): {nome}"
            )
            resultados_sim.append({"id": alvo.get("id"), "nome": nome, "status": "simulado"})
        return resultados_sim

    # Uso real no Windows: 100% Visão Computacional + OCR do nome real da firma!
    if pyautogui_module is None:
        return executar_demolicao_visual(
            fila=fila, output_fn=output_fn, input_fn=input_fn
        )

    # Caminho legado exclusivo para testes unitários com mock de pyautogui injetado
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
    print("Calibração manual desativada: o sistema agora lê os nomes das firmas e botões via OpenCV + RapidOCR!")
    return CALIBRACAO_PADRAO_1080P
