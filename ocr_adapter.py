"""Adapter modular de captura via screenshot/OCR para o Capitalism Lab.

Desacoplado do motor lógico (`analyzer.py`). Nenhuma leitura de memória ou
modificação de executáveis do jogo é realizada.

Dependências opcionais para captura real:
    pip install mss pillow pytesseract
E o binário do Tesseract OCR instalado no sistema (Windows/Linux/macOS).
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from data_loader import CAMPOS_OBRIGATORIOS, Unidade


@dataclass(frozen=True)
class RegiaoCaptura:
    """Coordenadas de recorte de tela para leitura OCR de um campo específico."""

    campo: str
    x: int
    y: int
    largura: int
    altura: int


def parse_numero_ocr(texto: str) -> float:
    """Converte strings OCR de valores monetários/numéricos em float.

    Suporta formatos como: '$1,250,000', '-$18,000', '($18,000)', '1.5M', '420K'.
    """
    limpo = texto.strip()
    if not limpo:
        raise ValueError("Texto OCR vazio para conversão numérica.")

    negativo = ("(" in limpo and ")" in limpo) or limpo.startswith("-")
    limpo = limpo.replace("(", "").replace(")", "").replace("$", "").replace(" ", "")

    multiplicador = 1.0
    upper = limpo.upper()
    if upper.endswith("B"):
        multiplicador = 1_000_000_000.0
        limpo = limpo[:-1]
    elif upper.endswith("M"):
        multiplicador = 1_000_000.0
        limpo = limpo[:-1]
    elif upper.endswith("K"):
        multiplicador = 1_000.0
        limpo = limpo[:-1]

    limpo = limpo.replace(",", "")
    limpo = re.sub(r"[^0-9.\-]", "", limpo)
    if not limpo or limpo in {"-", "."}:
        raise ValueError(f"Não foi possível extrair número de: {texto!r}")

    valor = abs(float(limpo)) * multiplicador
    return -valor if negativo else valor


def carregar_regioes(caminho: str | Path) -> list[dict[str, RegiaoCaptura]]:
    """Carrega um arquivo JSON de regiões OCR agrupadas por unidade."""
    path = Path(caminho)
    if not path.exists():
        raise FileNotFoundError(
            f"Arquivo de regiões OCR não encontrado: {path}. "
            "Crie ou calibre as coordenadas antes de usar --ocr."
        )
    dados = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(dados, list):
        raise ValueError("O JSON de regiões OCR deve conter uma lista de unidades.")

    unidades_regioes: list[dict[str, RegiaoCaptura]] = []
    for item in dados:
        mapa: dict[str, RegiaoCaptura] = {}
        for campo, rect in item.items():
            mapa[campo] = RegiaoCaptura(
                campo=campo,
                x=int(rect["x"]),
                y=int(rect["y"]),
                largura=int(rect["largura"]),
                altura=int(rect["altura"]),
            )
        unidades_regioes.append(mapa)
    return unidades_regioes


class TesseractBackend:
    """Backend OCR real usando `mss` (screenshot) + `Pillow` + `pytesseract`."""

    def __init__(self, lang: str = "eng") -> None:
        self.lang = lang

    def __call__(self, regiao: RegiaoCaptura) -> str:
        try:
            import mss  # type: ignore[import-not-found]
            import pytesseract  # type: ignore[import-not-found]
            from PIL import Image  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Dependências de OCR ausentes. Instale com: "
                "pip install mss pillow pytesseract"
            ) from exc

        import os
        import shutil
        from pathlib import Path

        if shutil.which("tesseract") is None:
            candidatos = [
                Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
                Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
                Path(os.environ.get("LOCALAPPDATA", ""))
                / "Programs"
                / "Tesseract-OCR"
                / "tesseract.exe",
            ]
            for caminho in candidatos:
                if caminho.exists():
                    pytesseract.pytesseract.tesseract_cmd = str(caminho)
                    break

        monitor = {
            "left": regiao.x,
            "top": regiao.y,
            "width": regiao.largura,
            "height": regiao.altura,
        }
        with mss.mss() as sct:
            screenshot = sct.grab(monitor)
            imagem = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
        return pytesseract.image_to_string(imagem, lang=self.lang).strip()


class OCRAdapter:
    """Captura visual da interface do Capitalism Lab via OCR."""

    def __init__(
        self,
        regioes: dict[str, RegiaoCaptura] | None = None,
        ocr_backend: Callable[[RegiaoCaptura], str] | None = None,
    ) -> None:
        self.regioes = regioes or {}
        self._ocr_backend = ocr_backend

    def capturar_regiao(self, regiao: RegiaoCaptura) -> str:
        """Captura e lê texto de uma região da tela usando o backend configurado."""
        if self._ocr_backend is None:
            self._ocr_backend = TesseractBackend()
        return self._ocr_backend(regiao)

    def extrair_unidade(
        self,
        regioes_unidade: dict[str, RegiaoCaptura],
        indice: int = 1,
    ) -> Unidade:
        """Extrai uma única unidade a partir do mapa de regiões OCR."""
        lidos: dict[str, str] = {}
        for campo, regiao in regioes_unidade.items():
            lidos[campo] = self.capturar_regiao(regiao)

        return Unidade(
            id=lidos.get("id") or f"OCR-{indice:03d}",
            nome=lidos.get("nome") or f"Unidade {indice}",
            tipo=(lidos.get("tipo") or "loja").strip().lower(),
            meses_ativos=int(parse_numero_ocr(lidos.get("meses_ativos", "12"))),
            receita_mensal=parse_numero_ocr(lidos.get("receita_mensal", "0")),
            lucro_liquido_mensal=parse_numero_ocr(
                lidos.get("lucro_liquido_mensal", "0")
            ),
            valor_ativos=parse_numero_ocr(lidos.get("valor_ativos", "0")),
            custo_fixo_mensal=parse_numero_ocr(lidos.get("custo_fixo_mensal", "0")),
            fornece_interno=lidos.get("fornece_interno", "false").strip().lower()
            in {"true", "1", "sim", "s", "yes"},
            dependentes_ativos=int(
                parse_numero_ocr(lidos.get("dependentes_ativos", "0"))
            ),
            tendencia_lucro_3m=(lidos.get("tendencia_lucro_3m") or "estavel")
            .strip()
            .lower(),
        )

    def extrair_unidades(
        self,
        lista_regioes: list[dict[str, RegiaoCaptura]] | None = None,
    ) -> list[Unidade]:
        """Extrai registros de unidades via OCR e retorna objetos `Unidade`."""
        alvos = lista_regioes if lista_regioes is not None else ([self.regioes] if self.regioes else [])
        if not alvos:
            raise ValueError(
                "Nenhuma região OCR fornecida. Passe `lista_regioes` ou configure `regioes_ocr.json`."
            )
        return [
            self.extrair_unidade(regioes_unidade, indice=i)
            for i, regioes_unidade in enumerate(alvos, start=1)
        ]

    @staticmethod
    def exportar_para_csv(unidades: list[Unidade], destino: str | Path) -> Path:
        """Exporta unidades capturadas para o formato CSV padronizado do pipeline."""
        path = Path(destino)
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(CAMPOS_OBRIGATORIOS))
            writer.writeheader()
            for unidade in unidades:
                dados: dict[str, Any] = asdict(unidade)
                if unidade.dependentes_ids:
                    dados["dependentes_ativos"] = ";".join(unidade.dependentes_ids)
                writer.writerow({campo: dados[campo] for campo in CAMPOS_OBRIGATORIOS})
        return path
