"""Adapter modular (esqueleto) para futura captura via OCR/screenshot.

Desacoplado do motor lógico (`analyzer.py`). Nenhuma leitura de memória ou
modificação de executáveis do jogo é realizada.
"""

from __future__ import annotations

import csv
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


class OCRAdapter:
    """Esqueleto de captura visual da interface do Capitalism Lab via OCR.

    Para uso real, injete um `ocr_backend` com assinatura:
        ocr_backend(regiao: RegiaoCaptura) -> str
    """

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
            raise NotImplementedError(
                "Nenhum backend OCR configurado. Instale e injete um backend "
                "(ex.: pytesseract + Pillow/mss) em OCRAdapter(ocr_backend=...)."
            )
        return self._ocr_backend(regiao)

    def extrair_unidades(self) -> list[Unidade]:
        """Extrai registros de unidades via OCR e retorna objetos `Unidade`."""
        if self._ocr_backend is None:
            raise NotImplementedError(
                "extrair_unidades requer um backend OCR configurado."
            )
        raise NotImplementedError(
            "Implemente o mapeamento específico do layout de tela do jogo "
            "utilizando `capturar_regiao` para cada RegiaoCaptura."
        )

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
