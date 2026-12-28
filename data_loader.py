"""Ingestão e validação de dados de unidades do Capitalism Lab (CSV/JSON)."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TIPOS_VALIDOS = {"loja", "fabrica", "fazenda", "mina", "pd", "sede"}
TENDENCIAS_VALIDAS = {"subindo", "estavel", "caindo"}

CAMPOS_OBRIGATORIOS = (
    "id",
    "nome",
    "tipo",
    "meses_ativos",
    "receita_mensal",
    "lucro_liquido_mensal",
    "valor_ativos",
    "custo_fixo_mensal",
    "fornece_interno",
    "dependentes_ativos",
    "tendencia_lucro_3m",
)


@dataclass
class Unidade:
    """Representa uma empresa/unidade operacional no portfólio."""

    id: str
    nome: str
    tipo: str
    meses_ativos: int
    receita_mensal: float
    lucro_liquido_mensal: float
    valor_ativos: float
    custo_fixo_mensal: float
    fornece_interno: bool
    dependentes_ativos: int
    tendencia_lucro_3m: str
    dependentes_ids: list[str] = field(default_factory=list)
    valor_terreno: float = 0.0


def _parse_bool(valor: Any, campo: str = "fornece_interno") -> bool:
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)) and valor in (0, 1):
        return bool(valor)
    if isinstance(valor, str):
        normalizado = valor.strip().lower()
        if normalizado in {"true", "1", "sim", "s", "yes", "y"}:
            return True
        if normalizado in {"false", "0", "nao", "não", "n", "no"}:
            return False
    raise ValueError(f"Valor booleano inválido para '{campo}': {valor!r}")


def _parse_dependentes(valor: Any) -> tuple[int, list[str]]:
    if valor is None:
        return 0, []
    if isinstance(valor, bool):
        raise ValueError(f"Valor inválido para 'dependentes_ativos': {valor!r}")
    if isinstance(valor, int):
        if valor < 0:
            raise ValueError("'dependentes_ativos' não pode ser negativo.")
        return valor, []
    if isinstance(valor, list):
        ids = [str(item).strip() for item in valor if str(item).strip()]
        return len(ids), ids
    if isinstance(valor, str):
        texto = valor.strip()
        if not texto:
            return 0, []
        if texto.isdigit():
            return int(texto), []
        separador = ";" if ";" in texto else "|"
        ids = [item.strip() for item in texto.split(separador) if item.strip()]
        return len(ids), ids
    raise ValueError(f"Valor inválido para 'dependentes_ativos': {valor!r}")


def _normalizar_tipo(valor: Any) -> str:
    if not isinstance(valor, str):
        raise ValueError(f"Tipo inválido: {valor!r}")
    texto = valor.strip().lower()
    substituicoes = {"fábrica": "fabrica", "p&d": "pd", "p_d": "pd"}
    texto = substituicoes.get(texto, texto)
    if texto not in TIPOS_VALIDOS:
        raise ValueError(
            f"Tipo '{valor}' inválido. Permitidos: {sorted(TIPOS_VALIDOS)}"
        )
    return texto


def _normalizar_tendencia(valor: Any) -> str:
    if not isinstance(valor, str):
        raise ValueError(f"Tendência inválida: {valor!r}")
    texto = valor.strip().lower().replace("estável", "estavel")
    if texto not in TENDENCIAS_VALIDAS:
        raise ValueError(
            f"Tendência '{valor}' inválida. Permitidas: {sorted(TENDENCIAS_VALIDAS)}"
        )
    return texto


def _parse_float(valor: Any, campo: str) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Valor numérico inválido para '{campo}': {valor!r}") from exc


def _parse_int(valor: Any, campo: str) -> int:
    try:
        numero = int(float(valor))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Valor inteiro inválido para '{campo}': {valor!r}") from exc
    if numero < 0:
        raise ValueError(f"Campo '{campo}' não pode ser negativo: {numero}")
    return numero


def _construir_unidade(registro: dict[str, Any], indice: int) -> Unidade:
    faltantes = [c for c in CAMPOS_OBRIGATORIOS if c not in registro]
    if faltantes:
        raise ValueError(
            f"Registro #{indice} sem campos obrigatórios: {', '.join(faltantes)}"
        )

    uid = str(registro["id"]).strip()
    nome = str(registro["nome"]).strip()
    if not uid or not nome:
        raise ValueError(f"Registro #{indice} possui 'id' ou 'nome' vazio.")

    contagem_dep, ids_dep = _parse_dependentes(registro["dependentes_ativos"])

    return Unidade(
        id=uid,
        nome=nome,
        tipo=_normalizar_tipo(registro["tipo"]),
        meses_ativos=_parse_int(registro["meses_ativos"], "meses_ativos"),
        receita_mensal=_parse_float(registro["receita_mensal"], "receita_mensal"),
        lucro_liquido_mensal=_parse_float(
            registro["lucro_liquido_mensal"], "lucro_liquido_mensal"
        ),
        valor_ativos=_parse_float(registro["valor_ativos"], "valor_ativos"),
        custo_fixo_mensal=_parse_float(
            registro["custo_fixo_mensal"], "custo_fixo_mensal"
        ),
        fornece_interno=_parse_bool(registro["fornece_interno"], "fornece_interno"),
        dependentes_ativos=contagem_dep,
        tendencia_lucro_3m=_normalizar_tendencia(registro["tendencia_lucro_3m"]),
        dependentes_ids=ids_dep,
    )


def carregar_unidades(caminho: str | Path) -> list[Unidade]:
    """Carrega e valida unidades de um arquivo CSV ou JSON."""
    path = Path(caminho)
    if not path.exists():
        raise FileNotFoundError(f"Arquivo de unidades não encontrado: {path}")

    sufixo = path.suffix.lower()
    if sufixo == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames is None:
                raise ValueError(f"CSV vazio ou sem cabeçalho: {path}")
            return [_construir_unidade(row, i) for i, row in enumerate(reader, start=1)]

    if sufixo == ".json":
        with path.open("r", encoding="utf-8") as fh:
            conteudo = json.load(fh)
        if isinstance(conteudo, dict) and "unidades" in conteudo:
            registros = conteudo["unidades"]
        elif isinstance(conteudo, list):
            registros = conteudo
        else:
            raise ValueError(
                "JSON deve ser uma lista de unidades ou objeto com chave 'unidades'."
            )
        if not isinstance(registros, list):
            raise ValueError("Lista de unidades inválida no JSON.")
        return [
            _construir_unidade(row, i) for i, row in enumerate(registros, start=1)
        ]

    raise ValueError(f"Formato não suportado '{sufixo}'. Use .csv ou .json.")
