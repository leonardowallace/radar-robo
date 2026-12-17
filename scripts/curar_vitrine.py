"""Curadoria automática da vitrine pelos MAIS VENDIDOS do Mercado Livre (sem preço).

Desde dez/2026 o ML bloqueia (403 PolicyAgent) a consulta de ofertas/preço para este app,
mas os mais vendidos por categoria (/highlights), o nome e as fotos (/products/{id}) seguem
liberados. Este script escolhe os produtos sozinho:

  1. para cada tema do Radar, acha as categorias do ML (domain_discovery);
  2. pega o ranking de mais vendidos de cada categoria e intercala as categorias;
  3. confere o nome (tema certo, sem duplicado de cor/variação, infantil vai para kids);
  4. guarda até POR_TEMA produtos por tema com foto, nome, posição e link de afiliado.

Saída: data/vitrine.json (o que o site mostra) e data/execucao.json (resumo).
Produtos marcados como destaque no painel (/admin) entram primeiro, sem preço.
Uso: python scripts/curar_vitrine.py   (ML_CLIENT_ID / ML_CLIENT_SECRET no ambiente)
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import atualizar_precos as a  # noqa: E402
import descobrir_produtos as d  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
POR_TEMA = int(os.environ.get("POR_TEMA", "24"))


def info_produto(prod: str, token: str) -> dict | None:
    st, info = a.http("GET", f"{a.API}/products/{prod}", token)
    time.sleep(a.PAUSA)
    if st != 200 or not isinstance(info, dict) or info.get("status") not in (None, "active"):
        return None
    fotos = info.get("pictures") or []
    return {"titulo": info.get("name"), "imagem": (fotos[0].get("url") if fotos else None)}


def main() -> None:
    token = a.pegar_token()
    agora = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    vitrine: list[dict] = []
    resumo: dict = {}
    for tema, termos in d.TEMAS.items():
        cats = d.categorias_do_tema(termos, token)
        filas = [d.mais_vendidos(c, token) for c in cats]
        escolhidos = 0
        vistos: set = set()
        for rodada in range(max((len(f) for f in filas), default=0)):
            for fila in filas:
                if escolhidos >= POR_TEMA or rodada >= len(fila):
                    continue
                prod = fila[rodada]
                if prod in vistos or prod in d.REMOVIDOS:
                    continue
                vistos.add(prod)
                tema_certo = d.tema_do_produto(tema, prod, token)
                if not tema_certo:
                    continue
                info = info_produto(prod, token)
                if not info or not info["titulo"]:
                    continue
                escolhidos += 1
                vitrine.append({
                    "link": a.montar_link(prod, None, d.AFILIADO),
                    "produto": prod,
                    "titulo": info["titulo"],
                    "imagem": info["imagem"],
                    "categoria": tema_certo,
                    "posicao": escolhidos,          # ordem de venda dentro do tema (1 = mais vendido)
                    "mais_vendido": True,
                    "disponivel": True,
                    "verificado_em": agora,
                })
            if escolhidos >= POR_TEMA:
                break
        resumo[tema] = {"categorias": len(cats), "produtos": escolhidos}
        a.anotar("notice", f"curadoria: {tema}: {escolhidos} produtos de {len(cats)} categorias")

    # destaques escolhidos à mão no painel continuam aparecendo (sem preço)
    catalogo = json.loads((RAIZ / "data/catalogo.json").read_text(encoding="utf-8"))
    ja = {v["link"] for v in vitrine}
    antigos = {p["link"]: p for p in json.loads((RAIZ / "data/produtos.json").read_text(encoding="utf-8"))}
    for c in catalogo:
        if c.get("destaque") and c.get("ativo", True) and c["link"] not in ja:
            p = antigos.get(c["link"], {})
            vitrine.insert(0, {"link": c["link"], "titulo": c.get("titulo") or p.get("titulo"),
                               "imagem": p.get("imagem"), "categoria": c.get("categoria"),
                               "destaque": True, "disponivel": True, "verificado_em": agora})

    if len(vitrine) < 30:
        a.anotar("error", f"curadoria: só {len(vitrine)} produtos; vitrine anterior mantida")
        sys.exit(1)
    (RAIZ / "data/vitrine.json").write_text(json.dumps(vitrine, ensure_ascii=False, separators=(",", ":")),
                                            encoding="utf-8")
    execucao = {"executado_em": agora, "metodo": "curadoria pelos mais vendidos (sem preço)",
                "na_vitrine": len(vitrine), "temas": resumo,
                "precos": "desligados: o ML bloqueia a consulta de ofertas para este app (403 PolicyAgent)"}
    (RAIZ / "data/execucao.json").write_text(json.dumps(execucao, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    a.anotar("notice", f"curadoria: vitrine com {len(vitrine)} produtos")


if __name__ == "__main__":
    main()
