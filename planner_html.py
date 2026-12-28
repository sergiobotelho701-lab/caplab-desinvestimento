"""Gera página HTML interativa e serve via localhost para abrir sem bloqueio no Edge/Chrome."""

from __future__ import annotations

import http.server
import json
import os
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any

from analyzer import (
    VEREDITOS_DEMOLICAO,
    ConfigAnalise,
    ResultadoAnalise,
)


def abrir_painel_no_navegador(
    caminho_html: Path,
    manter_servidor: bool = True,
) -> None:
    """Abre o painel via `http://127.0.0.1:<porta>/painel_demolicao.html`.

    Por que localhost em vez de `file:///C:/Users/Sérgio%20Filho/...`?
    No Windows com pastas que têm espaço e acento (`Sérgio Filho`), o Microsoft Edge
    quebra o argumento `file://` passado pelo `webbrowser.open` e cai na página inicial
    do MSN! Servindo em `http://127.0.0.1:<porta>/`, abre 100% das vezes em qualquer
    navegador (Edge, Chrome, Firefox) e ainda permite salvar `fila_demolicao.json`
    direto na pasta do projeto com 1 clique (sem precisar procurar em Downloads)!
    """
    pasta = caminho_html.resolve().parent
    nome_arquivo = caminho_html.name

    class PainelHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(pasta), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            return  # Silencia log poluído no terminal

        def do_POST(self) -> None:
            if self.path == "/api/salvar_fila":
                tamanho = int(self.headers.get("Content-Length", "0"))
                corpo = self.rfile.read(tamanho).decode("utf-8")
                destino_fila = pasta / "fila_demolicao.json"
                destino_fila.write_text(corpo, encoding="utf-8")
                resposta = json.dumps(
                    {"ok": True, "caminho": str(destino_fila)}, ensure_ascii=False
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(resposta)))
                self.end_headers()
                self.wfile.write(resposta)
                print(
                    f"\n[OK] Fila salva direto na pasta do projeto: {destino_fila}\n"
                    "     Agora basta dar dois cliques em DEMOLIR_EM_LOTE.bat!"
                )
                return
            self.send_error(404)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]

    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", porta), PainelHandler)
    url = f"http://127.0.0.1:{porta}/{nome_arquivo}"

    print(f"\nAbrindo painel em: {url}")
    if sys.platform.startswith("win"):
        try:
            os.startfile(url)  # type: ignore[attr-defined]
        except OSError:
            subprocess.Popen(["cmd", "/c", "start", "", url], shell=False)
    else:
        webbrowser.open(url)

    if manter_servidor:
        print(
            "Servidor local do painel ativo (mantenha esta janela aberta enquanto escolhe as empresas;\n"
            "aperte Ctrl+C ou feche a janela quando terminar)."
        )
        try:
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            servidor.server_close()
    else:
        t = threading.Thread(target=servidor.serve_forever, daemon=True)
        t.start()


def gerar_painel_planejamento_html(
    resultados: list[ResultadoAnalise],
    info_save: dict[str, Any],
    config: ConfigAnalise,
    destino: str | Path = "painel_demolicao.html",
) -> Path:
    """Cria `painel_demolicao.html` autocontido com os dados reais do save."""
    path = Path(destino)
    firmas_meta: dict[str, dict[str, Any]] = info_save.get("firmas_meta", {})

    # No Capitalism Lab, a lista de Firmas (Ordenar: Nome) ordena alfabeticamente pelo nome exibido
    ordenados_por_nome = sorted(
        resultados,
        key=lambda r: (
            r.unidade.nome.casefold(),
            int(r.unidade.id) if r.unidade.id.isdigit() else 0,
        ),
    )
    indice_lista_nome = {r.unidade.id: idx for idx, r in enumerate(ordenados_por_nome)}

    registros_js: list[dict[str, Any]] = []
    for r in resultados:
        u = r.unidade
        meta = firmas_meta.get(u.id, {})
        sugerido_demolir = r.veredito in VEREDITOS_DEMOLICAO and not (
            u.fornece_interno and u.dependentes_ativos > 0
        )

        registros_js.append(
            {
                "id": u.id,
                "nome": u.nome,
                "tipo": u.tipo,
                "tipo_jogo": meta.get("firm_type_label", u.tipo),
                "tipo_raw": meta.get("firm_type_raw", u.tipo),
                "cidade": meta.get("city_name", "-"),
                "empresa": meta.get(
                    "company_name", info_save.get("player_company_name", "")
                ),
                "meses_ativos": u.meses_ativos,
                "receita_mensal": round(u.receita_mensal, 2),
                "lucro_mensal": round(u.lucro_liquido_mensal, 2),
                "lucro_12m": round(meta.get("profit_12m", r.lucro_anualizado), 2),
                "valor_ativos": round(u.valor_ativos, 2),
                "valor_terreno": round(
                    u.valor_terreno
                    if u.valor_terreno > 0
                    else meta.get("land_value", 0.0),
                    2,
                ),
                "roa": round(r.roa_anualizado, 4),
                "spread": round(r.spread_capital, 4),
                "fornece_interno": u.fornece_interno,
                "dependentes": u.dependentes_ativos,
                "tendencia": u.tendencia_lucro_3m,
                "veredito": r.veredito,
                "justificativa": r.justificativa,
                "plano_acao": r.plano_acao,
                "impacto": round(r.impacto_financeiro_recuperavel, 2),
                "ordem_nome_jogo": indice_lista_nome[u.id],
                "selecionada": sugerido_demolir,
            }
        )

    payload_json = json.dumps(
        {
            "save": {
                "game_id": info_save.get("game_id", ""),
                "pasta_save": info_save.get("pasta_save", ""),
                "data_jogo": info_save.get("data_jogo", ""),
                "corporacao": info_save.get("player_company_name", ""),
                "hurdle_rate": config.hurdle_rate_anual,
            },
            "firmas": registros_js,
        },
        ensure_ascii=False,
    )

    html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Demolição & Reestruturação — Capitalism Lab ({info_save.get("player_company_name", "Save")})</title>
<style>
  :root {{
    --bg: #0e171d;
    --panel: #15222b;
    --border: #263946;
    --text: #e6eef3;
    --muted: #8fa6b5;
    --gold: #e0b44c;
    --red: #e05a5a;
    --green: #4bbf7a;
    --blue: #4da3e0;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 20px;
    font-family: Segoe UI, system-ui, -apple-system, sans-serif;
    background: var(--bg); color: var(--text);
  }}
  header {{
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 14px; padding: 16px 20px; background: var(--panel);
    border: 1px solid var(--border); border-radius: 8px; margin-bottom: 14px;
  }}
  h1 {{ margin: 0; font-size: 1.25rem; color: var(--gold); }}
  .sub {{ font-size: 0.85rem; color: var(--muted); margin-top: 4px; }}
  .kpis {{ display: flex; gap: 16px; flex-wrap: wrap; }}
  .kpi {{
    background: #101b22; border: 1px solid var(--border); border-radius: 6px;
    padding: 8px 14px; min-width: 155px;
  }}
  .kpi .lbl {{ font-size: 0.74rem; color: var(--muted); text-transform: uppercase; }}
  .kpi .val {{ font-size: 1.15rem; font-weight: 700; margin-top: 2px; }}
  .guide-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
    gap: 12px; margin-bottom: 14px;
  }}
  .guide-card {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 8px;
    padding: 12px 15px; font-size: 0.85rem; line-height: 1.45;
  }}
  .guide-card h3 {{ margin: 0 0 6px 0; font-size: 0.92rem; }}
  .toolbar {{
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 8px; padding: 12px 16px; margin-bottom: 14px;
  }}
  input[type="search"], select {{
    background: #0d151b; color: var(--text); border: 1px solid var(--border);
    border-radius: 5px; padding: 7px 10px; font-size: 0.9rem;
  }}
  button {{
    cursor: pointer; border: 1px solid var(--border); border-radius: 5px;
    padding: 8px 13px; font-size: 0.88rem; font-weight: 600;
    background: #1c2e3a; color: var(--text);
  }}
  button:hover {{ filter: brightness(1.12); }}
  button.primary {{
    background: var(--red); border-color: #ff7b7b; color: #fff; font-size: 0.95rem;
    padding: 10px 18px;
  }}
  .toast {{
    display: none; background: rgba(75,191,122,0.18); border: 1px solid var(--green);
    color: #b7f5cf; padding: 10px 16px; border-radius: 6px; margin-bottom: 14px;
    font-weight: 600;
  }}
  table {{
    width: 100%; border-collapse: collapse; background: var(--panel);
    border: 1px solid var(--border); border-radius: 8px; overflow: hidden;
    font-size: 0.84rem;
  }}
  th, td {{
    padding: 8px 9px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top;
  }}
  th {{ background: #101b22; color: var(--muted); font-weight: 600; position: sticky; top: 0; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  tr.marked {{ background: rgba(224, 90, 90, 0.14); }}
  tr:hover {{ background: rgba(255, 255, 255, 0.04); }}
  .badge {{
    display: inline-block; padding: 2px 7px; border-radius: 4px; font-size: 0.75rem; font-weight: 600;
  }}
  .b-del {{ background: rgba(224,90,90,0.22); color: #ff8e8e; }}
  .b-warn {{ background: rgba(224,180,76,0.22); color: var(--gold); }}
  .b-ok {{ background: rgba(75,191,122,0.18); color: var(--green); }}
  .neg {{ color: #ff8080; }}
  .pos {{ color: var(--green); }}
  .acao-txt {{ color: var(--muted); font-size: 0.79rem; max-width: 340px; }}
</style>
</head>
<body>

<header>
  <div>
    <h1>Demolição em Lote & Guia de Reestruturação — <span id="corpName"></span></h1>
    <div class="sub">Save: <span id="gameId"></span> | Data no jogo: <span id="gameDate"></span> | Lido direto do Insight</div>
  </div>
  <div class="kpis">
    <div class="kpi"><div class="lbl">Marcadas p/ Demolir</div><div class="val" id="kpiCount" style="color:var(--red)">0</div></div>
    <div class="kpi"><div class="lbl">Prejuízo Anual Cortado</div><div class="val" id="kpiLoss" style="color:var(--green)">$0</div></div>
    <div class="kpi"><div class="lbl">Caixa de Terrenos (Na Hora)</div><div class="val" id="kpiLand" style="color:var(--gold)">$0</div></div>
  </div>
</header>

<div class="guide-grid">
  <div class="guide-card" style="border-left: 4px solid var(--red);">
    <h3 style="color:#ff8e8e;">Por que DEMOLIR + VENDER TERRENO (e nunca "Vender")?</h3>
    No Capitalism Lab, pôr firma à venda quase nunca acha comprador. Ao escolher <strong>Demolir Firma e Vender Terreno</strong>, o jogo encerra o custo fixo mensal imediatamente e deposita o <strong>Valor do Terreno</strong> direto no seu caixa na mesma hora.
  </div>
  <div class="guide-card" style="border-left: 4px solid var(--gold);">
    <h3 style="color:var(--gold);">O que significa REESTRUTURAR?</h3>
    Significa <strong>não demolir no cego</strong> porque: (a) a firma abastece outras lojas/fábricas suas (<em>Protegida por Cadeia Vertical</em> — demoli-la deixaria suas lojas sem produto!), ou (b) o prejuízo parou de piorar. Veja na coluna <strong>O que fazer no jogo</strong> o ajuste exato (subir preço interno, trocar produto encalhado, cortar slots 3x3 ociosos ou <em>Relocate Firm</em>). Se você já decidiu abandonar essa linha, basta marcar a caixinha dela para demolir junto!
  </div>
  <div class="guide-card" style="border-left: 4px solid var(--blue);">
    <h3 style="color:var(--blue);">Passo a passo (2 cliques)</h3>
    1. Revise as empresas marcadas abaixo e clique em <strong>Salvar Fila de Demolição</strong>.<br>
    2. No jogo pausado (<code>0</code>), abra <strong>Detalhe da Corp → Firmas</strong> (Filtro: <strong>Todo</strong>, Ordenar: <strong>Nome</strong>) e rode <code>DEMOLIR_EM_LOTE.bat</code>.
  </div>
</div>

<div id="toast" class="toast"></div>

<div class="toolbar">
  <input type="search" id="q" placeholder="Buscar nome ou cidade (ex: Sawpit, Concessionária, Fábrica)..." style="min-width:280px">
  <select id="fTipo"><option value="">Todos os tipos</option></select>
  <select id="fCidade"><option value="">Todas as cidades</option></select>
  <select id="fVeredito">
    <option value="">Todos os vereditos</option>
    <option value="DEMOLIR">Recomendadas p/ DEMOLIR</option>
    <option value="REESTRUTURAR">Em REESTRUTURAR (ver ajustes)</option>
    <option value="PREJUIZO">Todas no prejuízo (Lucro/mês &lt; 0)</option>
    <option value="MARCADAS">Apenas marcadas p/ demolir</option>
  </select>
  <button type="button" id="btnMarkFiltered">Marcar filtradas</button>
  <button type="button" id="btnUnmarkFiltered">Desmarcar filtradas</button>
  <button type="button" id="btnResetRec">Restaurar recomendação</button>
  <div style="flex:1"></div>
  <label style="font-size:0.86rem;color:var(--muted)">
    Ação no jogo:
    <select id="modoTerreno">
      <option value="vender_terreno">Demolir Firma e Vender Terreno</option>
      <option value="manter_terreno">Demolir Apenas a Firma (manter terreno)</option>
    </select>
  </label>
  <button type="button" class="primary" id="btnExport">Salvar Fila de Demolição</button>
</div>

<table>
  <thead>
    <tr>
      <th>Demolir</th>
      <th>Pos. (A-Z)</th>
      <th>Nome da Firma</th>
      <th>Tipo</th>
      <th>Cidade</th>
      <th class="num">Lucro/mês</th>
      <th class="num">Lucro 12m</th>
      <th class="num">ROA</th>
      <th class="num">Caixa do Terreno</th>
      <th>Veredito</th>
      <th>O que fazer no jogo</th>
    </tr>
  </thead>
  <tbody id="tbody"></tbody>
</table>

<script>
const DATA = {payload_json};
const state = DATA.firmas.map(f => ({{ ...f, inicial: f.selecionada }}));

document.getElementById("corpName").textContent = DATA.save.corporacao || "Minha Corporação";
document.getElementById("gameId").textContent = DATA.save.game_id;
document.getElementById("gameDate").textContent = DATA.save.data_jogo;

const fmtMoney = v => (v < 0 ? "-$" : "$") + Math.round(Math.abs(v)).toLocaleString("en-US");
const fmtPct = v => (v * 100).toFixed(1) + "%";

function popularFiltros() {{
  const tipos = [...new Set(state.map(f => f.tipo_jogo))].sort();
  const cidades = [...new Set(state.map(f => f.cidade))].sort();
  const selT = document.getElementById("fTipo");
  tipos.forEach(t => {{ const o = document.createElement("option"); o.value = t; o.textContent = t; selT.appendChild(o); }});
  const selC = document.getElementById("fCidade");
  cidades.forEach(c => {{ const o = document.createElement("option"); o.value = c; o.textContent = c; selC.appendChild(o); }});
}}

function filtradas() {{
  const q = document.getElementById("q").value.trim().toLowerCase();
  const t = document.getElementById("fTipo").value;
  const c = document.getElementById("fCidade").value;
  const v = document.getElementById("fVeredito").value;
  return state.filter(f => {{
    if (q && !(f.nome.toLowerCase().includes(q) || f.cidade.toLowerCase().includes(q) || String(f.id).includes(q))) return false;
    if (t && f.tipo_jogo !== t) return false;
    if (c && f.cidade !== c) return false;
    if (v === "DEMOLIR" && !f.veredito.startsWith("DEMOLIR")) return false;
    if (v === "REESTRUTURAR" && !f.veredito.startsWith("REESTRUTURAR")) return false;
    if (v === "PREJUIZO" && f.lucro_mensal >= 0) return false;
    if (v === "MARCADAS" && !f.selecionada) return false;
    return true;
  }});
}}

function atualizarKPIs() {{
  const marcadas = state.filter(f => f.selecionada);
  const perdaAnual = marcadas.reduce((acc, f) => acc + (f.lucro_mensal < 0 ? Math.abs(f.lucro_mensal * 12) : 0), 0);
  const terrenos = marcadas.reduce((acc, f) => acc + Math.max(f.valor_terreno || 0, 0), 0);
  document.getElementById("kpiCount").textContent = marcadas.length + " / " + state.length;
  document.getElementById("kpiLoss").textContent = fmtMoney(perdaAnual);
  document.getElementById("kpiLand").textContent = fmtMoney(terrenos);
}}

function badgeClass(veredito) {{
  if (veredito.startsWith("DEMOLIR")) return "b-del";
  if (veredito.startsWith("REESTRUTURAR")) return "b-warn";
  return "b-ok";
}}

function render() {{
  const lista = filtradas();
  const tb = document.getElementById("tbody");
  tb.innerHTML = "";
  for (const f of lista) {{
    const tr = document.createElement("tr");
    if (f.selecionada) tr.className = "marked";
    if (f.tipo_raw === "hq") tr.style.opacity = "0.55";
    tr.innerHTML = `
      <td><input type="checkbox" ${{f.selecionada ? "checked" : ""}} ${{f.tipo_raw === "hq" ? "disabled title='Sede principal não pode ser demolida'" : ""}}></td>
      <td>#${{f.ordem_nome_jogo + 1}}</td>
      <td><strong>${{f.nome}}</strong><br><span style="color:var(--muted);font-size:0.76rem">${{f.meses_ativos}} meses ativos</span></td>
      <td>${{f.tipo_jogo}}</td>
      <td>${{f.cidade}}</td>
      <td class="num ${{f.lucro_mensal < 0 ? 'neg' : 'pos'}}">${{fmtMoney(f.lucro_mensal)}}</td>
      <td class="num ${{f.lucro_12m < 0 ? 'neg' : 'pos'}}">${{fmtMoney(f.lucro_12m)}}</td>
      <td class="num">${{fmtPct(f.roa)}}</td>
      <td class="num">${{fmtMoney(f.valor_terreno)}}</td>
      <td><span class="badge ${{badgeClass(f.veredito)}}">${{f.veredito}}</span><div style="font-size:0.75rem;color:var(--muted);margin-top:3px">${{f.justificativa}}</div></td>
      <td class="acao-txt">${{f.plano_acao || ""}}</td>
    `;
    const cb = tr.querySelector("input[type=checkbox]");
    cb.addEventListener("change", () => {{
      f.selecionada = cb.checked;
      tr.className = f.selecionada ? "marked" : "";
      atualizarKPIs();
    }});
    tb.appendChild(tr);
  }}
  atualizarKPIs();
}}

document.getElementById("q").addEventListener("input", render);
document.getElementById("fTipo").addEventListener("change", render);
document.getElementById("fCidade").addEventListener("change", render);
document.getElementById("fVeredito").addEventListener("change", render);

document.getElementById("btnMarkFiltered").addEventListener("click", () => {{
  filtradas().forEach(f => {{ if (f.tipo_raw !== "hq") f.selecionada = true; }});
  render();
}});
document.getElementById("btnUnmarkFiltered").addEventListener("click", () => {{
  filtradas().forEach(f => {{ f.selecionada = false; }});
  render();
}});
document.getElementById("btnResetRec").addEventListener("click", () => {{
  state.forEach(f => {{ f.selecionada = f.inicial; }});
  render();
}});

document.getElementById("btnExport").addEventListener("click", async () => {{
  const alvos = state
    .filter(f => f.selecionada && f.tipo_raw !== "hq")
    .sort((a, b) => a.ordem_nome_jogo - b.ordem_nome_jogo);

  if (alvos.length === 0) {{
    alert("Nenhuma firma marcada para demolição.");
    return;
  }}

  const fila = {{
    game_id: DATA.save.game_id,
    data_jogo: DATA.save.data_jogo,
    corporacao: DATA.save.corporacao,
    modo_demolicao: document.getElementById("modoTerreno").value,
    total_firmas_corporacao: state.length,
    total_demolir: alvos.length,
    alvos: alvos.map(f => ({{
      id: f.id,
      nome: f.nome,
      tipo_jogo: f.tipo_jogo,
      cidade: f.cidade,
      ordem_nome_jogo: f.ordem_nome_jogo,
      lucro_mensal: f.lucro_mensal,
      valor_terreno: f.valor_terreno,
      veredito: f.veredito
    }}))
  }};

  const jsonStr = JSON.stringify(fila, null, 2);
  const toast = document.getElementById("toast");

  // Tenta salvar direto na pasta do projeto via servidor local 127.0.0.1
  if (location.protocol.startsWith("http")) {{
    try {{
      const resp = await fetch("/api/salvar_fila", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: jsonStr
      }});
      if (resp.ok) {{
        const info = await resp.json();
        toast.style.display = "block";
        toast.textContent = `Fila salva direto em ${{info.caminho}} (${{alvos.length}} firmas)! Agora dê dois cliques em DEMOLIR_EM_LOTE.bat.`;
        return;
      }}
    }} catch (e) {{}}
  }}

  // Fallback caso aberto como arquivo solto
  const blob = new Blob([jsonStr], {{ type: "application/json" }});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "fila_demolicao.json";
  a.click();
  URL.revokeObjectURL(a.href);
}});

popularFiltros();
render();
</script>
</body>
</html>
"""
    path.write_text(html, encoding="utf-8")
    return path
