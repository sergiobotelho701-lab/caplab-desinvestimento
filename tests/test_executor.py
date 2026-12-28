"""Testes unitários do executor assistido (`executor.py`)."""

from types import SimpleNamespace

from analyzer import (
    VEREDITO_FECHAR,
    VEREDITO_REESTRUTURAR_PROTEGIDA,
    ConfigAnalise,
    ResultadoAnalise,
    analisar_unidade,
)
from data_loader import Unidade
from executor import CoordenadaAcao, ExecutorAssistido


def _resultado_fechar(uid: str = "U1") -> ResultadoAnalise:
    u = Unidade(
        id=uid,
        nome=f"Loja {uid}",
        tipo="loja",
        meses_ativos=24,
        receita_mensal=40_000.0,
        lucro_liquido_mensal=-10_000.0,
        valor_ativos=80_000.0,
        custo_fixo_mensal=25_000.0,
        fornece_interno=False,
        dependentes_ativos=0,
        tendencia_lucro_3m="caindo",
    )
    return analisar_unidade(u, ConfigAnalise())


def test_dry_run_padrao_e_confirmacao_individual() -> None:
    respostas = iter(["s", "n"])
    mensagens: list[str] = []
    executor = ExecutorAssistido(
        input_fn=lambda _: next(respostas),
        output_fn=mensagens.append,
    )
    assert executor.dry_run is True

    resultados = [_resultado_fechar("U1"), _resultado_fechar("U2")]
    historico = executor.executar_plano(resultados)

    assert [h["status"] for h in historico] == ["simulado", "cancelado_usuario"]
    assert any("[DRY-RUN]" in m for m in mensagens)


def test_live_ativa_failsafe_e_clica_apenas_apos_confirmacao() -> None:
    cliques: list[tuple[int, int]] = []
    fake_gui = SimpleNamespace(
        FAILSAFE=False,
        click=lambda x, y: cliques.append((x, y)),
    )
    executor = ExecutorAssistido(
        dry_run=False,
        coordenadas={"U1": CoordenadaAcao(x=100, y=200)},
        input_fn=lambda _: "s",
        output_fn=lambda _: None,
        pyautogui_module=fake_gui,
    )
    historico = executor.executar_plano([_resultado_fechar("U1")])

    assert fake_gui.FAILSAFE is True
    assert cliques == [(100, 200)]
    assert historico[0]["status"] == "executado"


def test_bloqueio_explicito_para_fornecedor_interno_protegido() -> None:
    u = Unidade(
        id="F1",
        nome="Fábrica Crítica",
        tipo="fabrica",
        meses_ativos=30,
        receita_mensal=200_000.0,
        lucro_liquido_mensal=-15_000.0,
        valor_ativos=1_000_000.0,
        custo_fixo_mensal=60_000.0,
        fornece_interno=True,
        dependentes_ativos=3,
        tendencia_lucro_3m="caindo",
    )
    resultado_forcado = ResultadoAnalise(
        unidade=u,
        lucro_anualizado=-180_000.0,
        roa_anualizado=-0.18,
        spread_capital=-0.30,
        indice_dreno_caixa=0.25,
        margem_liquida=-0.075,
        veredito=VEREDITO_FECHAR,
        justificativa="Teste de guardrail",
        impacto_financeiro_recuperavel=180_000.0,
    )
    executor = ExecutorAssistido(
        dry_run=True,
        input_fn=lambda _: (_ for _ in ()).throw(AssertionError("Não deve perguntar")),
        output_fn=lambda _: None,
    )
    historico = executor.executar_plano([resultado_forcado])
    assert historico[0]["status"] == "bloqueado_cadeia_vertical"

    resultado_normal = analisar_unidade(u, ConfigAnalise())
    assert resultado_normal.veredito == VEREDITO_REESTRUTURAR_PROTEGIDA
