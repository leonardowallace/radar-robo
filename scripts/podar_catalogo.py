"""Poda o catálogo: só os maiores descontos de cada categoria, no máximo LIMITE_TOTAL produtos.

Nenhum produto é intocável (nem os cadastrados à mão, nem os destaques). Cada um disputa vaga
pelo desconto, olhando os últimos JANELA_DIAS dias (7) do histórico de preços:
- sai se o preço atual subiu: está acima do menor preço dos últimos 7 dias (+ TOLERANCIA);
- sai se está indisponível ou sem desconto;
- desconto = maior entre (preço "de" → atual) e (maior preço dos 7 dias → atual);
- quem perde a vaga para outro produto de desconto maior na categoria também sai.
As vagas são divididas por igual entre as categorias; a que tem menos candidatos que a sua
fatia devolve as vagas que sobram. Categoria nova entra sozinha na divisão.
Os podados vão para data/podados.json (id → data); a descoberta os ignora por QUARENTENA_DIAS
dias e depois eles podem voltar a concorrer, já com histórico novo.

Variáveis: LIMITE_TOTAL (1000), JANELA_DIAS (7), TOLERANCIA (0.005), QUARENTENA_DIAS (7),
CATEGORIAS_EXTRAS (separadas por vírgula).
Uso: python scripts/podar_catalogo.py [--simular]
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
import atualizar_precos as a  # noqa: E402

LIMITE_TOTAL = int(os.environ.get("LIMITE_TOTAL", "1000"))
EXTRAS = [c.strip() for c in os.environ.get("CATEGORIAS_EXTRAS", "").split(",") if c.strip()]
QUARENTENA = int(os.environ.get("QUARENTENA_DIAS", "7"))
JANELA = int(os.environ.get("JANELA_DIAS", "7"))
TOLERANCIA = float(os.environ.get("TOLERANCIA", "0.005"))
FREIO = float(os.environ.get("FREIO_PODA", "0.4"))  # nunca apaga mais que 40% de uma vez (falha da API não esvazia o site)
FORCAR = os.environ.get("FORCAR_PODA") == "1"  # 0,5%: arredondamento não conta como alta
PODADOS = Path(a.CATALOGO).parent / "podados.json"


def desconto(p: dict | None) -> tuple[float, float]:
    """(percentual, valor em R$) do desconto nos últimos JANELA dias; (0, 0) se o produto deve sair."""
    if not p or not p.get("disponivel", True) or not p.get("preco"):
        return 0.0, 0.0
    preco = p["preco"]
    corte = (datetime.now(timezone.utc) - timedelta(days=JANELA)).isoformat()
    janela = [v for t, v in p.get("historico") or [] if t >= corte and v]
    janela.append(preco)
    if preco > min(janela) * (1 + TOLERANCIA):  # o preço subiu na semana
        return 0.0, 0.0
    ref = max([p.get("preco_original") or 0, *janela])
    if ref <= preco:
        return 0.0, 0.0
    return (ref - preco) / ref, ref - preco


def distribuir(total: int, disponiveis: dict[str, int]) -> dict[str, int]:
    """Divide as vagas por igual; quem tem menos candidatos que a fatia devolve o resto aos demais."""
    vagas = {c: 0 for c in disponiveis}
    abertas = {c for c, n in disponiveis.items() if n > 0}
    restante = total
    while abertas and restante > 0:
        fatia = restante // len(abertas)
        if fatia == 0:  # sobrou menos que uma vaga por categoria: dá uma a uma, a quem tem mais candidatos
            for c in sorted(abertas, key=lambda c: disponiveis[c] - vagas[c], reverse=True)[:restante]:
                vagas[c] += 1
            break
        cheias = {c for c in abertas if disponiveis[c] - vagas[c] <= fatia}
        if cheias:
            for c in cheias:
                restante -= disponiveis[c] - vagas[c]
                vagas[c] = disponiveis[c]
            abertas -= cheias
        else:
            for c in abertas:
                vagas[c] += fatia
            restante -= fatia * len(abertas)
    return vagas


def main() -> None:
    simular = "--simular" in sys.argv
    catalogo = json.loads(a.CATALOGO.read_text(encoding="utf-8"))
    produtos = {p["link"]: p for p in json.loads(a.PRODUTOS.read_text(encoding="utf-8"))}

    candidatos: dict[str, list[tuple[tuple[float, float], dict]]] = defaultdict(list)
    for c in catalogo:
        cat = c.get("categoria") or "outros"
        d = desconto(produtos.get(c["link"]))
        if d[0] > 0:
            candidatos[cat].append((d, c))
    for cat in EXTRAS:
        candidatos.setdefault(cat, [])
    categorias = sorted(candidatos)

    vagas = distribuir(LIMITE_TOTAL, {cat: len(candidatos[cat]) for cat in categorias})

    mantidos: list[dict] = []
    for cat in categorias:
        ordem = sorted(candidatos[cat], key=lambda x: x[0], reverse=True)
        mantidos.extend(c for _, c in ordem[: vagas[cat]])

    chaves = {c["link"] for c in mantidos}
    podados = [c for c in catalogo if c["link"] not in chaves]
    novo = [c for c in catalogo if c["link"] in chaves]  # mantém a ordem original

    print(f"catálogo: {len(catalogo)} → {len(novo)} (podados {len(podados)})")
    for cat in categorias:
        n = sum(1 for c in novo if (c.get("categoria") or "outros") == cat)
        cortes = [d[0] for d, c in candidatos[cat] if c["link"] in chaves]
        print(f"  {cat:16s} {n:4d}  (desconto mínimo mantido: {min(cortes) * 100:.0f}%)" if cortes else f"  {cat:16s} {n:4d}")
    if simular:
        print("simulação: nada gravado")
        return
    if len(catalogo) >= 100 and len(podados) > len(catalogo) * FREIO and not FORCAR:
        a.anotar("warning", f"poda travada pelo freio: apagaria {len(podados)} de {len(catalogo)} "
                 f"(> {FREIO:.0%}). Nada gravado. Se for de propósito, rode com FORCAR_PODA=1.")
        return

    hoje = a.agora()[:10]
    limite = (datetime.now(timezone.utc) - timedelta(days=QUARENTENA)).strftime("%Y-%m-%d")
    antigos = json.loads(PODADOS.read_text(encoding="utf-8")) if PODADOS.exists() else {}
    if isinstance(antigos, list):  # formato antigo: só ids
        antigos = {i: hoje for i in antigos}
    ids = {i: d for i, d in antigos.items() if d >= limite}  # quarentena vencida: pode voltar
    ids.update({i: hoje for i in (a.produto_do_texto(c["link"]) for c in podados) if i})
    PODADOS.write_text(json.dumps(dict(sorted(ids.items())), indent=0) + "\n", encoding="utf-8")
    a.CATALOGO.write_text(json.dumps(novo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    a.PRODUTOS.write_text(
        json.dumps([p for l, p in produtos.items() if l in chaves], ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
