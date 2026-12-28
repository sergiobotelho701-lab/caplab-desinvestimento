"""Executor assistido de ações de desinvestimento com confirmação individual.

Por padrão opera em modo dry-run. Qualquer automação via PyAutoGUI exige
`pyautogui.FAILSAFE = True` e confirmação explícita `[S/N]` por unidade.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from analyzer import (
    VEREDITO_FECHAR,
    VEREDITO_VENDER,
    VEREDITO_VENDER_OPORTUNIDADE,
    ResultadoAnalise,
)

VEREDITOS_EXECUTAVEIS = {
    VEREDITO_FECHAR,
    VEREDITO_VENDER,
    VEREDITO_VENDER_OPORTUNIDADE,
}


@dataclass(frozen=True)
class CoordenadaAcao:
    """Coordenada de tela para execução assistida de uma ação."""

    x: int
    y: int


class ExecutorAssistido:
    """Executa ou simula ações de venda/fechamento uma unidade por vez."""

    def __init__(
        self,
        dry_run: bool = True,
        coordenadas: dict[str, CoordenadaAcao] | None = None,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
        pyautogui_module: Any = None,
    ) -> None:
        self.dry_run = dry_run
        self.coordenadas = coordenadas or {}
        self._input = input_fn
        self._output = output_fn
        self._pyautogui = pyautogui_module

    def _obter_pyautogui(self) -> Any:
        gui = self._pyautogui
        if gui is None:
            import pyautogui  # type: ignore[import-not-found]

            gui = pyautogui
            self._pyautogui = gui
        gui.FAILSAFE = True
        return gui

    @staticmethod
    def _eh_protegida(resultado: ResultadoAnalise) -> bool:
        u = resultado.unidade
        return u.fornece_interno and u.dependentes_ativos > 0

    def executar_plano(self, resultados: list[ResultadoAnalise]) -> list[dict[str, Any]]:
        """Percorre unidades elegíveis exigindo confirmação `[S/N]` individual."""
        gui = None
        if not self.dry_run:
            gui = self._obter_pyautogui()

        historico: list[dict[str, Any]] = []
        modo = "DRY-RUN" if self.dry_run else "LIVE"

        for r in resultados:
            u = r.unidade
            if r.veredito not in VEREDITOS_EXECUTAVEIS:
                continue
            if self._eh_protegida(r):
                self._output(
                    f"[BLOQUEADO] {u.nome} ({u.id}) é fornecedora interna com "
                    f"{u.dependentes_ativos} dependente(s) ativo(s). Ação recusada."
                )
                historico.append(
                    {
                        "id": u.id,
                        "nome": u.nome,
                        "veredito": r.veredito,
                        "status": "bloqueado_cadeia_vertical",
                    }
                )
                continue

            self._output(
                f"\n[{modo}] {u.nome} ({u.id}) | {r.veredito}\n"
                f"  Lucro/mês: ${u.lucro_liquido_mensal:,.0f} | "
                f"ROA: {r.roa_anualizado:.1%} | Spread: {r.spread_capital:+.1%}\n"
                f"  Valor Ativos: ${u.valor_ativos:,.0f} | "
                f"Impacto Recup.: ${r.impacto_financeiro_recuperavel:,.0f}\n"
                f"  Motivo: {r.justificativa}"
            )
            resposta = self._input("Confirmar execução desta ação? [S/N]: ").strip().lower()
            if resposta not in {"s", "sim"}:
                self._output(f"  -> Ignorada: {u.nome} ({u.id}).")
                historico.append(
                    {
                        "id": u.id,
                        "nome": u.nome,
                        "veredito": r.veredito,
                        "status": "cancelado_usuario",
                    }
                )
                continue

            if self.dry_run:
                self._output(
                    f"  -> [DRY-RUN] Simulada ação '{r.veredito}' em {u.nome} ({u.id})."
                )
                historico.append(
                    {
                        "id": u.id,
                        "nome": u.nome,
                        "veredito": r.veredito,
                        "status": "simulado",
                    }
                )
            else:
                assert gui is not None
                gui.FAILSAFE = True
                coord = self.coordenadas.get(u.id)
                if coord is None:
                    self._output(
                        f"  -> [LIVE] Sem coordenada mapeada para {u.id}; clique não executado."
                    )
                    historico.append(
                        {
                            "id": u.id,
                            "nome": u.nome,
                            "veredito": r.veredito,
                            "status": "sem_coordenada",
                        }
                    )
                    continue
                gui.click(coord.x, coord.y)
                self._output(
                    f"  -> [LIVE] Clique executado em ({coord.x}, {coord.y}) para {u.nome}."
                )
                historico.append(
                    {
                        "id": u.id,
                        "nome": u.nome,
                        "veredito": r.veredito,
                        "status": "executado",
                    }
                )

        return historico
