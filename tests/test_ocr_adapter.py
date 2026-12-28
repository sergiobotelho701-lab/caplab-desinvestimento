"""Testes unitários do adapter OCR (`ocr_adapter.py`)."""

from ocr_adapter import OCRAdapter, RegiaoCaptura, parse_numero_ocr


def test_parse_numero_ocr_formatos_comuns() -> None:
    assert parse_numero_ocr("$1,250,000") == 1_250_000.0
    assert parse_numero_ocr("-$18,000") == -18_000.0
    assert parse_numero_ocr("($9,500)") == -9_500.0
    assert parse_numero_ocr("1.5M") == 1_500_000.0
    assert parse_numero_ocr("420K") == 420_000.0


def test_ocr_adapter_extrai_unidade_com_backend_injetado() -> None:
    respostas = {
        "id": "OCR-1",
        "nome": "Loja Central OCR",
        "tipo": "loja",
        "meses_ativos": "12",
        "receita_mensal": "$150,000",
        "lucro_liquido_mensal": "-$10,000",
        "valor_ativos": "800K",
        "custo_fixo_mensal": "$30,000",
        "fornece_interno": "false",
        "dependentes_ativos": "0",
        "tendencia_lucro_3m": "caindo",
    }
    adapter = OCRAdapter(ocr_backend=lambda regiao: respostas[regiao.campo])
    regioes = {
        campo: RegiaoCaptura(campo=campo, x=0, y=0, largura=100, altura=20)
        for campo in respostas
    }
    unidades = adapter.extrair_unidades([regioes])
    assert len(unidades) == 1
    u = unidades[0]
    assert u.nome == "Loja Central OCR"
    assert u.lucro_liquido_mensal == -10_000.0
    assert u.valor_ativos == 800_000.0
