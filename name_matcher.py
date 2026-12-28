"""Leitura OCR ultrarrápida e comparação estrita de nomes de firmas no Capitalism Lab.

Garante que o demolidor automático NUNCA clique numa firma por índice cego:
  1. Lê o título amarelo de cada cartão visível na lista `Empresas` (`RapidOCR`).
  2. Lê a barra inferior com ícone de lápis `[✏️]` dentro da janela individual da firma.
  3. Valida com trava tripla antes de aceitar equivalência:
     - Prefixo da corporação do jogador (na lista de cartões).
     - Número identificador da firma 100% idêntico (`005` NUNCA casa com `006`).
     - Tipo da firma (`Shopping` NUNCA casa com `Fábrica` nem `Poço de petróleo`) e Cidade.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

_OCR_INSTANCE: Any = None


def obter_motor_ocr() -> Any:
    """Inicializa o RapidOCR (ONNX Runtime CPU, puro pip, sem Tesseract externo) uma única vez."""
    global _OCR_INSTANCE
    if _OCR_INSTANCE is None:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

        _OCR_INSTANCE = RapidOCR()
    return _OCR_INSTANCE


def remover_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def reparar_tokens_numericos_ocr(texto: str) -> str:
    """Corrige confusões clássicas de OCR apenas dentro de tokens numéricos (`0o1`->`001`, `01l`->`011`, `Q06`->`006`)."""
    t = (
        texto.replace("（", "(")
        .replace("）", ")")
        .replace("[", "(")
        .replace("]", ")")
    )

    # Caso OCR grude letras com números tipo "DepartmentStore0o1(Istanbul)" -> separa antes de reparar dígitos
    def _reparar_bloco_digitos(match: re.Match[str]) -> str:
        bloco = match.group(0)
        if not any(c.isdigit() for c in bloco):
            return bloco
        trad = str.maketrans({"o": "0", "O": "0", "Q": "0", "l": "1", "I": "1", "|": "1"})
        return bloco.translate(trad)

    # Repara sequências de 2..5 caracteres formadas apenas por dígitos e {o,O,Q,l,I,|} delimitadas por não-letras
    t = re.sub(r"(?<![A-Za-z])[0-9oOqQlIi|]{2,5}(?![A-Za-z])", _reparar_bloco_digitos, t)
    # E também quando grudado após letra maiúscula/minúscula seguido de '(' ou fim, ex: "Store0o1("
    t = re.sub(r"(?<=[A-Za-z])[0-9][0-9oOqQlIi|]{1,4}(?=$|[\s\(\)])", _reparar_bloco_digitos, t)
    return t


def normalizar_texto_firma(texto: str) -> str:
    s = remover_acentos(texto or "")
    s = reparar_tokens_numericos_ocr(s)
    s = s.lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _compactar_alfanum(texto: str) -> str:
    return re.sub(r"[^a-z0-9]", "", texto.lower())


def _remover_prefixo_corporacao(texto_norm: str, corp_norm: str) -> tuple[bool, str]:
    """Verifica se `texto_norm` começa com `corp_norm` (tolerando pontuação/OCR leve no S.A.) e retorna `(achou, restante)`."""
    if not corp_norm:
        return True, texto_norm

    palavras_corp = [p for p in re.findall(r"[a-z0-9]+", corp_norm) if p]
    if not palavras_corp:
        return True, texto_norm

    corp_compacto = "".join(palavras_corp)
    # Tenta consumir os primeiros tokens de texto_norm que formam o nome da corporação
    tokens = list(re.finditer(r"[a-z0-9]+", texto_norm))
    melhor_corte: int | None = None
    melhor_sim = 0.0

    max_k = min(len(tokens), len(palavras_corp) + 2)
    for k in range(1, max_k + 1):
        cand = "".join( m.group(0) for m in tokens[:k] )
        sim = SequenceMatcher(None, cand, corp_compacto).ratio()
        if sim >= 0.80 and sim >= melhor_sim:
            melhor_sim = sim
            melhor_corte = tokens[k - 1].end()

    if melhor_corte is not None:
        restante = texto_norm[melhor_corte:].lstrip(" .-_:")
        return True, restante

    # Caso OCR tenha juntado corp + tipo sem espaço (ex: "easysacafeteria")
    texto_comp = _compactar_alfanum(texto_norm)
    n = len(corp_compacto)
    if len(texto_comp) >= n and SequenceMatcher(None, texto_comp[:n], corp_compacto).ratio() >= 0.83:
        # Localiza posição aproximada no texto_norm após n caracteres alfanuméricos
        cont = 0
        pos = 0
        for idx, ch in enumerate(texto_norm):
            if ch.isalnum():
                cont += 1
                if cont == n:
                    pos = idx + 1
                    break
        return True, texto_norm[pos:].lstrip(" .-_:")

    return False, texto_norm


@dataclass(frozen=True)
class DecomposicaoFirma:
    bruto: str
    normalizado: str
    tem_corporacao: bool
    tipo_compacto: str
    numeros: tuple[int, ...]
    cidade_compacta: str
    corpo_compacto: str


def decompor_nome_firma(texto: str, corporacao: str = "") -> DecomposicaoFirma:
    norm = normalizar_texto_firma(texto)
    corp_norm = normalizar_texto_firma(corporacao) if corporacao and corporacao != "-" else ""
    tem_corp, corpo = _remover_prefixo_corporacao(norm, corp_norm)

    # Extrai cidade do primeiro parêntese `(Cidade)` ou `(Cidade` (caso truncado em 53 chars)
    m_cid = re.search(r"\(([^)]*)", corpo)
    cidade_compacta = _compactar_alfanum(m_cid.group(1)) if m_cid else ""

    # Tipo = tudo antes do primeiro número ou do primeiro '('
    m_corte_tipo = re.search(r"(\d+|\()", corpo)
    trecho_tipo = corpo[: m_corte_tipo.start()] if m_corte_tipo else corpo
    tipo_compacto = _compactar_alfanum(trecho_tipo)

    numeros = tuple(int(n) for n in re.findall(r"\d+", corpo))
    corpo_compacto = _compactar_alfanum(corpo)

    return DecomposicaoFirma(
        bruto=texto,
        normalizado=norm,
        tem_corporacao=tem_corp,
        tipo_compacto=tipo_compacto,
        numeros=numeros,
        cidade_compacta=cidade_compacta,
        corpo_compacto=corpo_compacto,
    )


def pontuar_equivalencia_firma(
    texto_lido: str,
    nome_alvo: str,
    corporacao: str = "",
    exigir_corporacao: bool = True,
) -> float:
    """Retorna score [0.0..1.0]. Retorna 0.0 se houver qualquer divergência de número, tipo, corp ou cidade."""
    if not texto_lido or not nome_alvo:
        return 0.0

    lido = decompor_nome_firma(texto_lido, corporacao=corporacao)
    alvo = decompor_nome_firma(nome_alvo, corporacao=corporacao)

    if exigir_corporacao and corporacao and corporacao != "-" and not lido.tem_corporacao:
        return 0.0

    # 1) Trava absoluta de números identificadores (ex.: 005 != 006; Shopping sem número != Poço 001)
    if alvo.numeros:
        if not lido.numeros:
            return 0.0
        if lido.numeros[0] != alvo.numeros[0]:
            return 0.0
        # Todos os números presentes em ambos devem bater na mesma ordem
        limite = min(len(alvo.numeros), len(lido.numeros))
        if lido.numeros[:limite] != alvo.numeros[:limite]:
            return 0.0
        # Se o alvo não é nome longo truncado (< 49 chars), exige mesma quantidade de números
        if len(nome_alvo.strip()) < 49 and len(lido.numeros) != len(alvo.numeros):
            return 0.0
    else:
        if lido.numeros:
            return 0.0

    # 2) Trava estrita do Tipo da firma (Shopping vs Fábrica vs Poço de petróleo)
    if not alvo.tipo_compacto or not lido.tipo_compacto:
        return 0.0
    sim_tipo = SequenceMatcher(None, lido.tipo_compacto, alvo.tipo_compacto).ratio()
    if sim_tipo < 0.78:
        return 0.0

    # 3) Trava estrita da Cidade (quando presente no nome alvo)
    if alvo.cidade_compacta:
        if not lido.cidade_compacta:
            return 0.0
        sim_cidade = SequenceMatcher(None, lido.cidade_compacta, alvo.cidade_compacta).ratio()
        if sim_cidade < 0.78:
            return 0.0
    else:
        sim_cidade = 1.0

    # 4) Similaridade global do corpo (sem o prefixo repetitivo da corporação)
    sim_corpo = SequenceMatcher(None, lido.corpo_compacto, alvo.corpo_compacto).ratio()
    if sim_corpo < 0.83:
        return 0.0

    return round(0.45 * sim_tipo + 0.25 * sim_cidade + 0.30 * sim_corpo, 4)


def encontrar_alvo_por_nome(
    texto_lido: str,
    alvos_pendentes: list[dict[str, Any]],
    corporacao: str = "",
    exigir_corporacao: bool = True,
    limiar: float = 0.84,
) -> tuple[dict[str, Any] | None, float]:
    """Procura em `alvos_pendentes` a firma cujo nome bate inequivocamente com `texto_lido`."""
    melhor_alvo: dict[str, Any] | None = None
    melhor_score = 0.0
    segundo_score = 0.0

    for alvo in alvos_pendentes:
        nome_alvo = str(alvo.get("nome") or "").strip()
        sc = pontuar_equivalencia_firma(
            texto_lido,
            nome_alvo,
            corporacao=corporacao,
            exigir_corporacao=exigir_corporacao,
        )
        if sc > melhor_score:
            segundo_score = melhor_score
            melhor_score = sc
            melhor_alvo = alvo
        elif sc > segundo_score:
            segundo_score = sc

    if melhor_alvo is None or melhor_score < limiar:
        return None, 0.0

    # Se duas firmas distintas empatarem muito perto com nomes diferentes, recusa por segurança
    if segundo_score >= limiar and (melhor_score - segundo_score) < 0.02:
        return None, 0.0

    return melhor_alvo, melhor_score


def ler_nomes_cartoes_lista(
    tela_bgr: Any,
    setas: list[Any],
    offset_x: int = 0,
    offset_y: int = 0,
) -> list[tuple[Any, str, float]]:
    """Lê via RapidOCR o título amarelo acima de cada cartão visível `(seta, texto_lido, confianca)`."""
    import cv2  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]

    if not setas:
        return []

    ocr = obter_motor_ocr()
    sh, sw = tela_bgr.shape[:2]
    resultados: list[tuple[Any, str, float]] = []

    for seta in setas:
        esc = float(getattr(seta, "escala", 1.0) or 1.0)
        lx = int(seta.x - offset_x)
        ly = int(seta.y - offset_y)

        # Faixa exata do cabeçalho do cartão (exclui ícone à esquerda em dx=-268 e scrollbar à direita em dx=+274)
        y1 = max(0, int(round(ly - 97 * esc)))
        y2 = max(y1 + 6, min(sh, int(round(ly - 77 * esc))))
        x1 = max(0, int(round(lx - 260 * esc)))
        x2 = max(x1 + 20, min(sw, int(round(lx + 266 * esc))))

        crop = tela_bgr[y1:y2, x1:x2]
        if crop.size == 0:
            resultados.append((seta, "", 0.0))
            continue

        # Recorta horizontalmente apenas a extensão das letras amarelas (mantendo pixels originais suaves!)
        b = crop[:, :, 0].astype(np.int16)
        g = crop[:, :, 1].astype(np.int16)
        r = crop[:, :, 2].astype(np.int16)
        amarelo = (r > 165) & (g > 165) & ((r - b) > 85)
        xs = np.where(amarelo.any(axis=0))[0]
        if len(xs) >= 5:
            c0 = max(0, int(xs[0]) - 6)
            c1 = min(crop.shape[1], int(xs[-1]) + 7)
            rec = crop[:, c0:c1]
        else:
            rec = crop

        up = cv2.resize(rec, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
        res, _ = ocr(up, use_det=False, use_cls=False, use_rec=True)
        if res and res[0]:
            txt = str(res[0][0]).strip()
            conf = float(res[0][1])
        else:
            txt, conf = "", 0.0
        resultados.append((seta, txt, conf))

    return resultados


def ler_nome_janela_firma_aberta(
    tela_bgr: Any,
    offset_x: int = 0,
    offset_y: int = 0,
) -> tuple[str | None, float]:
    """Lê o nome da firma na barra prateada inferior (ao lado do botão de lápis `[✏️]`) da janela individual.

    Retorna `(None, 0.0)` se o ícone de lápis não estiver visível na tela, ou `(texto, confianca)` se lido.
    """
    import cv2  # type: ignore[import-not-found]
    import numpy as np  # type: ignore[import-not-found]
    from game_vision import localizar_todos_templates

    achados = localizar_todos_templates(
        tela_bgr,
        "btn_lapis_nome.png",
        limiar=0.75,
        offset_x=offset_x,
        offset_y=offset_y,
    )
    if not achados:
        return None, 0.0

    lapis = max(achados, key=lambda a: a.confianca)
    esc = float(lapis.escala or 1.0)
    lx = int(lapis.x - offset_x)
    ly = int(lapis.y - offset_y)
    sh, sw = tela_bgr.shape[:2]

    y1 = max(0, int(round(ly - 9 * esc)))
    y2 = min(sh, int(round(ly + 9 * esc)))
    x1 = min(sw, max(0, int(round(lx + 14 * esc))))
    x2 = min(sw, max(x1 + 20, int(round(lx + 560 * esc))))
    bar = tela_bgr[y1:y2, x1:x2]
    if bar.size == 0:
        return "", 0.0

    gray = cv2.cvtColor(bar, cv2.COLOR_BGR2GRAY)
    escuro = gray < 95
    xs = np.where(escuro.any(axis=0))[0]
    if len(xs) >= 3:
        gaps = np.where(np.diff(xs) > int(45 * esc))[0]
        fim_x = int(xs[gaps[0]]) if len(gaps) else int(xs[-1])
        bar = bar[:, max(0, int(xs[0]) - 8) : min(bar.shape[1], fim_x + 10)]

    bg = tuple(int(v) for v in np.median(bar.reshape(-1, 3), axis=0))
    bar_pad = cv2.copyMakeBorder(bar, 6, 6, 10, 10, cv2.BORDER_CONSTANT, value=bg)
    up = cv2.resize(bar_pad, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)

    ocr = obter_motor_ocr()
    res, _ = ocr(up, use_det=False, use_cls=False, use_rec=True)
    if res and res[0]:
        return str(res[0][0]).strip(), float(res[0][1])
    return "", 0.0
