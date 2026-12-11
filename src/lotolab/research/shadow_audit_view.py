"""Standalone, offline read-only view of the Shadow audit report."""
from __future__ import annotations

from html import escape
from typing import Mapping


def _txt(value):
    return escape(str(value), quote=True)


def _num(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}".replace(".",",")


def _pct(value):
    return "—" if value is None else _num(value*100)+"%"


def render_shadow_audit(report: Mapping) -> str:
    p = report.get("portfolio",{})
    comparisons = []
    for threshold, observed in p.get("rates",{}).items():
        null = p.get("null_rates",{}).get(threshold)
        comparisons.append(
            f"<tr><th scope='row'>{_txt(threshold)}+</th><td>{_pct(observed)}</td><td>{_pct(null)}</td>"
            f"<td>{_num((observed-null)*100) if null is not None else '—'} pp</td></tr>"
        )
    pairs = [
        f"<tr><td>{_txt(r['a'])}</td><td>{_txt(r['b'])}</td><td>{_txt(r['n'])}</td>"
        f"<td>{_num(r['mean_overlap'])}/15</td><td>{_txt(r['identical'])}</td>"
        f"<td>{_num(r['hit_correlation'])}</td></tr>"
        for r in report.get("pairs",[])
    ]
    models = [
        f"<tr><th scope='row'>{_txt(name)}</th><td>{_txt(m['n'])}</td>"
        f"<td>{_num(m['mean_hits'])}</td><td>{_num(m['recent_20_mean'])}</td>"
        f"<td>{_pct(m.get('rates',{}).get('11'))}</td><td>{_pct(m.get('rates',{}).get('12'))}</td></tr>"
        for name,m in report.get("models",{}).items()
    ]
    errors = []
    for name,m in report.get("models",{}).items():
        details = "".join(f"<tr><td>{_txt(n)}</td><td>{_txt(e['false_positive'])}</td>"
                          f"<td>{_txt(e['false_negative'])}</td></tr>"
                          for n,e in m.get("errors_by_number",{}).items())
        errors.append(f"<details><summary>{_txt(name)}</summary><div class='scroll'><table>"
                      "<thead><tr><th>Dezena</th><th>Selecionada, não sorteada</th><th>Sorteada, não selecionada</th></tr></thead>"
                      f"<tbody>{details}</tbody></table></div></details>")
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>LotoLab — Auditoria científica V2</title>
<style>
:root{{color-scheme:dark;--bg:#08111f;--panel:#101d30;--text:#eaf1fb;--muted:#a4b7cd;--border:#2b405d}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,sans-serif}}
main{{max-width:1200px;margin:auto;padding:28px 18px 64px}}h1{{font-size:28px;margin:0}}h2{{font-size:19px;margin:0 0 10px}}
p{{margin:8px 0 16px;color:var(--muted)}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}}
article,section{{border:1px solid var(--border);border-radius:12px;background:var(--panel);padding:18px}}
article span{{display:block;font-size:13px;color:var(--muted)}}article strong{{font-size:25px;font-variant-numeric:tabular-nums}}
section{{margin-top:20px}}.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;text-align:left}}
th,td{{padding:9px 12px;border-bottom:1px solid var(--border);white-space:nowrap}}th{{font-weight:600}}
details{{margin:10px 0}}summary{{cursor:pointer}}footer{{margin-top:24px;color:var(--muted)}}a{{color:inherit}}
</style></head><body><main>
<header><h1>LotoLab / Auditoria científica V2</h1><p>Relatório somente leitura · Shadow Mode · Sem dinheiro real · {_txt(report.get('plan',''))}</p></header>
<div class="cards">
<article><span>Previsões avaliadas</span><strong>{_txt(report.get('evaluated',0))}</strong></article>
<article><span>Concursos completos</span><strong>{_txt(report.get('complete_contests',0))}</strong></article>
<article><span>Melhor acerto médio observado</span><strong>{_num(p.get('mean_best_hits'))}</strong></article>
<article><span>Melhor acerto médio nulo</span><strong>{_num(p.get('null_mean_best_hits'))}</strong></article>
</div>
<section><h2>Carteira virtual × nulo equivalente</h2><p>Mesma composição de jogos congelados por concurso; sorteio comum simulado. Análise exploratória, não prova de capacidade preditiva.</p><div class="scroll"><table><thead><tr><th>Faixa</th><th>Observado</th><th>Nulo simulado</th><th>Diferença</th></tr></thead><tbody>{''.join(comparisons)}</tbody></table></div><p>Simulações: {_txt(p.get('simulations','—'))} · Seed: {_txt(p.get('seed','—'))}</p></section>
<section><h2>Dependência e redundância</h2><p>Jogos aleatórios independentes compartilham em média nove dezenas. Correlação e sobreposição não são vantagem preditiva.</p><div class="scroll"><table><thead><tr><th>Modelo A</th><th>Modelo B</th><th>Concursos</th><th>Sobreposição</th><th>Idênticos</th><th>Correlação</th></tr></thead><tbody>{''.join(pairs)}</tbody></table></div></section>
<section><h2>Desempenho individual</h2><p>Comparação descritiva com média teórica de 9 acertos. A janela recente não autoriza seleção retrospectiva.</p><div class="scroll"><table><thead><tr><th>Modelo</th><th>N</th><th>Média total</th><th>Últimos 20</th><th>11+</th><th>12+</th></tr></thead><tbody>{''.join(models)}</tbody></table></div></section>
<section><h2>Laboratório de erros</h2><p>Contagens de discrepância históricas, não recomendação de dezenas futuras.</p>{''.join(errors)}</section>
<footer>Estado: {_txt(report.get('verdict','INSUFFICIENT_DATA'))} · Concursos {_txt(report.get('first_contest','—'))}–{_txt(report.get('last_contest','—'))} · Nenhuma promoção automática.</footer>
</main></body></html>"""
