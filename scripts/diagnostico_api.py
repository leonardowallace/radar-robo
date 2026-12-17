"""Diagnóstico: quais consultas da API do ML ainda respondem com o token do app. Não grava nada."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import atualizar_precos as a  # noqa: E402

tok = a.pegar_token()
prod = "MLB75984863"
testes = {
    "produto (nome/fotos)": f"/products/{prod}",
    "ofertas do produto": f"/products/{prod}/items?limit=1",
    "busca de catálogo": "/products/search?status=active&site_id=MLB&q=liquidificador&limit=2",
    "categorias por termo": "/sites/MLB/domain_discovery/search?q=liquidificador&limit=1",
    "mais vendidos": "/highlights/MLB/category/MLB1648",
    "busca do site": "/sites/MLB/search?q=liquidificador&limit=1",
    "item": "/items/MLB4330911507",
}
for nome, caminho in testes.items():
    st, r = a.http("GET", a.API + caminho, tok)
    extra = ""
    if isinstance(r, dict):
        extra = r.get("code") or r.get("message") or ",".join(list(r.keys())[:4])
    elif isinstance(r, list):
        extra = f"lista com {len(r)}"
    print(f"{st}  {nome:22}  {caminho}  {str(extra)[:80]}")
