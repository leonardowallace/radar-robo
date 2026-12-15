"""Gera data/vitrine.json: o que o site mostra, já respeitando o catálogo atual.

O site (repositório privado radar-de-preco, no Netlify) lê este arquivo direto daqui,
então remover/ocultar um produto ou trocar categoria/destaque no painel aparece na
vitrine logo depois da próxima execução, sem precisar de deploy.

Também escreve data/saude.json, um resumo curto para conferir se o robô está vivo.
Uso: python scripts/montar_vitrine.py
"""
import json
from datetime import datetime, timezone
from pathlib import Path

raiz = Path(__file__).resolve().parent.parent
catalogo = json.loads((raiz / "data/catalogo.json").read_text(encoding="utf-8"))
produtos = json.loads((raiz / "data/produtos.json").read_text(encoding="utf-8"))
execucao = json.loads((raiz / "data/execucao.json").read_text(encoding="utf-8"))

por_link = {c["link"]: c for c in catalogo if c.get("ativo", True)}
saida = []
for p in produtos:
    c = por_link.get(p["link"])
    if not c:
        continue  # removido ou fora da vitrine
    p = dict(p)
    p["categoria"] = c.get("categoria", p.get("categoria"))
    p["destaque"] = bool(c.get("destaque"))
    if c.get("titulo"):
        p["titulo"] = c["titulo"]
    for k in ("ofertas_top", "afiliado", "preco_anuncio_link", "ultimo_erro"):  # só diagnóstico
        p.pop(k, None)
    saida.append(p)

(raiz / "data/vitrine.json").write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

cad = execucao.get("cadastrados") or 0
saude = {
    "gerado_em": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    "precos_em": execucao.get("executado_em"),
    "na_vitrine": len(saida),
    "disponiveis": sum(1 for p in saida if p.get("disponivel")),
    "taxa_sucesso": round((execucao.get("atualizados") or 0) / cad, 3) if cad else None,
}
(raiz / "data/saude.json").write_text(json.dumps(saude, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"vitrine: {len(saida)} produtos · saúde: {saude}")
if saude["taxa_sucesso"] is not None and saude["taxa_sucesso"] < 0.6:
    print("::warning::menos de 60% dos preços atualizados nesta execução — ver data/execucao.json")
