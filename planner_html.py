"""Gera página HTML interativa (estilo Insight) para selecionar e demolir firmas em lote.

Abre direto no navegador sem servidor externo (100% offline/local):
  - Mostra todas as suas firmas reais lidas do save (`Insight.html` / `DATA/`).
  - Pré-marca automaticamente as recomendadas para `FECHAR` / `VENDER` (ou permite filtrar
    por tipo, cidade, prejuízo, ROA ou busca por nome para tirar o que saiu do planejamento).
  - Calcula a **ordem exata na lista de Firmas do jogo** (ordenada por Nome A-Z) e gera o
    arquivo `fila_demolicao.json` com 1 clique para o demolidor automático executar todas
    de uma vez no jogo sem confirmar uma a uma.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from analyzer import ConfigAnalise, ResultadoAnalise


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
        resultados, key=lambda r: (r.unidade.nome.casefold(), int(r.unidade.id) if r.unidade.id.isdigit() else 0)
    )
    indice_lista_nome = {
        r.unidade.id: idx for idx, r in enumerate(ordenados_por_nome)
    }

    registros_js: list[dict[str, Any]] = []
    for r in resultados:
        u = r.unidade
        meta = firmas_meta.get(u.id, {})
        sugerido_demolir = r.veredito in {
            "FECHAR",
            "VENDER",
            "VENDER (Custo de Oportunidade)",
        } and not (u.fornece_interno and u.dependentes_ativos > 0)

        registros_js.append(
            {
                "id": u.id,
                "nome": u.nome,
                "tipo": u.tipo,
                "tipo_jogo": meta.get("firm_type_label", u.tipo),
                "tipo_raw": meta.get("firm_type_raw", u.tipo),
                "cidade": meta.get("city_name", "-"),
                "empresa": meta.get("company_name", info_save.get("player_company_name", "")),
                "meses_ativos": u.meses_ativos,
                "receita_mensal": round(u.receita_mensal, 2),
                "lucro_mensal": round(u.lucro_liquido_mensal, 2),
                "lucro_12m": round(meta.get("profit_12m", r.lucro_anualizado), 2),
                "valor_ativos": round(u.valor_ativos, 2),
                "valor_terreno": round(meta.get("land_value", 0.0), 2),
                "roa": round(r.roa_anualizado, 4),
                "spread": round(r.spread_capital, 4),
                "fornece_interno": u.fornece_interno,
                "dependentes": u.dependentes_ativos,
                "tendencia": u.tendencia_lucro_3m,
                "veredito": r.veredito,
                "justificativa": r.justificativa,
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
<title>Demolição em Lote — Capitalism Lab ({info_save.get("player_company_name", "Save")})</title>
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
    border: 1px solid var(--border); border-radius: 8px; margin-bottom: 16px;
  }}
  h1 {{ margin: 0; font-size: 1.25rem; color: var(--gold); }}
  .sub {{ font-size: 0.85rem; color: var(--muted); margin-top: 4px; }}
  .kpis {{ display: flex; gap: 18px; flex-wrap: wrap; }}
  .kpi {{
    background: #101b22; border: 1px solid var(--border); border-radius: 6px;
    padding: 8px 14px; min-width: 150px;
  }}
  .kpi .lbl {{ font-size: 0.75rem; color: var(--muted); text-transform: uppercase; }}
  .kpi .val {{ font-size: 1.15rem; font-weight: 700; margin-top: 2px; }}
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
  .steps {{
    background: #13232e; border-left: 4px solid var(--gold);
    padding: 12px 16px; border-radius: 6px; margin-bottom: 16px; font-size: 0.9rem;
    line-height: 1.5;
  }}
  .steps code {{
    background: #0a1116; padding: 2px 6px; border-radius: 4px; color: var(--gold);
  }}
  table {{
    width: 100%; border-collapse: collapse; background: var(--panel);
    border: 1px solid var(--border); border-radius: 8px; overflow: hidden;
    font-size: 0.86rem;
  }}
  th, td {{
    padding: 9px 10px; border-bottom: 1px solid var(--border); text-align: left;
  }}
  th {{ background: #101b22; color: var(--muted); font-weight: 600; position: sticky; top: 0; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  tr.marked {{ background: rgba(224, 90, 90, 0.14); }}
  tr:hover {{ background: rgba(255, 255, 255, 0.04); }}
  .badge {{
    display: inline-block; padding: 2px 7px; border-radius: 4px; font-size: 0.76rem; font-weight: 600;
  }}
  .b-del {{ background: rgba(224,90,90,0.22); color: #ff8e8e; }}
  .b-warn {{ background: rgba(224,180,76,0.22); color: var(--gold); }}
  .b-ok {{ background: rgba(75,191,122,0.18); color: var(--green); }}
  .neg {{ color: #ff8080; }}
  .pos {{ color: var(--green); }}
</style>
</head>
<body>

<header>
  <div>
    <h1>Planejamento & Demolição em Lote — <span id="corpName"></span></h1>
    <div class="sub">Save: <span id="gameId"></span> | Data no jogo: <span id="gameDate"></span> | Lido direto do Insight</div>
  </div>
  <div class="kpis">
    <div class="kpi"><div class="lbl">Marcadas p/ Demolir</div><div class="val" id="kpiCount" style="color:var(--red)">0</div></div>
    <div class="kpi"><div class="lbl">Prejuízo Anual Cortado</div><div class="val" id="kpiLoss" style="color:var(--green)">$0</div></div>
    <div class="kpi"><div class="lbl">Terrenos / Ativos</div><div class="val" id="kpiAssets" style="color:var(--gold)">$0</div></div>
  </div>
</header>

<div class="steps">
  <strong>Como demolir todas de uma vez sem fazer uma por uma:</strong><br>
  1. Abaixo já estão marcadas as unidades fora de eficiência (você pode marcar/desmarcar qualquer empresa que saiu do seu planejamento — ex.: filtre por tipo ou cidade e clique em <em>Marcar filtradas</em>).<br>
  2. Escolha se quer <strong>Demolir + Vender Terreno</strong> ou <strong>Só Demolir Prédio</strong> e clique no botão vermelho <strong>Baixar fila_demolicao.json</strong> (salve na pasta do projeto ou deixe em <code>Downloads</code> que o script acha sozinho).<br>
  3. Com o jogo aberto na tela <strong>Detalhe da Corp → Firmas</strong> ordenada por <strong>Nome</strong> e filtro <strong>Todo</strong>, dê dois cliques em <code>DEMOLIR_EM_LOTE.bat</code>: ele vai demolir todas as empresas marcadas automaticamente em sequência (mova o mouse para o canto superior esquerdo da tela a qualquer momento para abortar na hora).
</div>

<div class="toolbar">
  <input type="search" id="q" placeholder="Buscar por nome ou cidade (ex: Sawpit, Concessionária, Fábrica)..." style="min-width:300px">
  <select id="fTipo"><option value="">Todos os tipos</option></select>
  <select id="fCidade"><option value="">Todas as cidades</option></select>
  <select id="fVeredito">
    <option value="">Todos os vereditos</option>
    <option value="RECOMENDADAS">Recomendadas p/ sair (FECHAR/VENDER)</option>
    <option value="PREJUIZO">Todas no prejuízo (Lucro/mês &lt; 0)</option>
    <option value="MARCADAS">Apenas marcadas p/ demolir</option>
  </select>
  <button type="button" id="btnMarkFiltered">Marcar filtradas</button>
  <button type="button" id="btnUnmarkFiltered">Desmarcar filtradas</button>
  <button type="button" id="btnResetRec">Restaurar recomendação</button>
  <div style="flex:1"></div>
  <label style="font-size:0.86rem;color:var(--muted)">
    Modo no jogo:
    <select id="modoTerreno">
      <option value="vender_terreno">Demolir Firma e Vender Terreno</option>
      <option value="manter_terreno">Demolir Apenas a Firma (manter terreno)</option>
    </select>
  </label>
  <button type="button" class="primary" id="btnExport">Baixar fila_demolicao.json</button>
</div>

<table>
  <thead>
    <tr>
      <th>Demolir</th>
      <th>Pos. Lista (A-Z)</th>
      <th>Nome da Firma</th>
      <th>Tipo</th>
      <th>Cidade</th>
      <th class="num">Meses</th>
      <th class="num">Lucro/mês</th>
      <th class="num">Lucro 12m</th>
      <th class="num">ROA</th>
      <th class="num">Ativos / Terreno</th>
      <th>Cadeia Interna</th>
      <th>Veredito</th>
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
    if (v === "RECOMENDADAS" && !(f.veredito.startsWith("VENDER") || f.veredito === "FECHAR")) return false;
    if (v === "PREJUIZO" && f.lucro_mensal >= 0) return false;
    if (v === "MARCADAS" && !f.selecionada) return false;
    return true;
  }});
}}

function atualizarKPIs() {{
  const marcadas = state.filter(f => f.selecionada);
  const perdaAnual = marcadas.reduce((acc, f) => acc + (f.lucro_mensal < 0 ? Math.abs(f.lucro_mensal * 12) : 0), 0);
  const ativos = marcadas.reduce((acc, f) => acc + Math.max(f.valor_ativos, 0), 0);
  document.getElementById("kpiCount").textContent = marcadas.length + " / " + state.length;
  document.getElementById("kpiLoss").textContent = fmtMoney(perdaAnual);
  document.getElementById("kpiAssets").textContent = fmtMoney(ativos);
}}

function badgeClass(veredito) {{
  if (veredito === "FECHAR" || veredito.startsWith("VENDER")) return "b-del";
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
    const depTxt = f.dependentes > 0 ? `Fornece (${{f.dependentes}} dep.)` : (f.fornece_interno ? "Interna" : "-");
    tr.innerHTML = `
      <td><input type="checkbox" ${{f.selecionada ? "checked" : ""}} ${{f.tipo_raw === "hq" ? "disabled title='Sede principal não pode ser demolida'" : ""}}></td>
      <td>#${{f.ordem_nome_jogo + 1}}</td>
      <td><strong>${{f.nome}}</strong></td>
      <td>${{f.tipo_jogo}}</td>
      <td>${{f.cidade}}</td>
      <td class="num">${{f.meses_ativos}}</td>
      <td class="num ${{f.lucro_mensal < 0 ? 'neg' : 'pos'}}">${{fmtMoney(f.lucro_mensal)}}</td>
      <td class="num ${{f.lucro_12m < 0 ? 'neg' : 'pos'}}">${{fmtMoney(f.lucro_12m)}}</td>
      <td class="num">${{fmtPct(f.roa)}}</td>
      <td class="num">${{fmtMoney(f.valor_ativos)}}</td>
      <td>${{depTxt}}</td>
      <td><span class="badge ${{badgeClass(f.veredito)}}" title="${{f.justificativa}}">${{f.veredito}}</span></td>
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

document.getElementById("btnExport").addEventListener("click", () => {{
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
      veredito: f.veredito
    }}))
  }};

  const blob = new Blob([JSON.stringify(fila, null, 2)], {{ type: "application/json" }});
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
