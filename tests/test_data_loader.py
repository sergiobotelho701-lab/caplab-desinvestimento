"""Testes unitários de ingestão de dados (`data_loader.py`)."""

import json
from pathlib import Path

import pytest

from data_loader import carregar_unidades


def test_carregar_exemplo_csv() -> None:
    caminho = Path(__file__).resolve().parent.parent / "exemplo_unidades.csv"
    unidades = carregar_unidades(caminho)
    assert len(unidades) == 11
    u3 = next(u for u in unidades if u.id == "U003")
    assert u3.fornece_interno is True
    assert u3.dependentes_ativos == 2
    assert u3.dependentes_ids == ["U001", "U005"]


def test_carregar_json_com_lista_dependentes(tmp_path: Path) -> None:
    arquivo = tmp_path / "unidades.json"
    dados = {
        "unidades": [
            {
                "id": "F1",
                "nome": "Fazenda Teste",
                "tipo": "fazenda",
                "meses_ativos": 12,
                "receita_mensal": 80000,
                "lucro_liquido_mensal": -5000,
                "valor_ativos": 400000,
                "custo_fixo_mensal": 20000,
                "fornece_interno": True,
                "dependentes_ativos": ["L1", "L2", "L3"],
                "tendencia_lucro_3m": "estável",
            }
        ]
    }
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    unidades = carregar_unidades(arquivo)
    assert len(unidades) == 1
    assert unidades[0].dependentes_ativos == 3
    assert unidades[0].tendencia_lucro_3m == "estavel"


def test_carregar_csv_campo_faltante_erro(tmp_path: Path) -> None:
    arquivo = tmp_path / "invalido.csv"
    arquivo.write_text("id,nome,tipo\nU1,Teste,loja\n", encoding="utf-8")
    with pytest.raises(ValueError, match="campos obrigatórios"):
        carregar_unidades(arquivo)
