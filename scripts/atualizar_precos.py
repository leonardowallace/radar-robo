"""Atualiza o catálogo e os preços pela API oficial do Mercado Livre.

Você só cadastra o link de afiliado e a categoria em data/catalogo.json.
O script descobre o resto sozinho:

1. Resolve o link (inclusive links curtos do gerador de afiliados) até achar
   o ID do anúncio (MLB...).
2. Pega um token OAuth "client_credentials" com ML_CLIENT_ID / ML_CLIENT_SECRET
   (Secrets do GitHub). Nada de login de usuário nem raspagem de página.
3. Consulta pelo produto de catálogo (a parte /p/MLB... do link):
   /products/{id} dá nome e foto; /products/{id}/items dá as ofertas dos
   vendedores, com preço. Exibe a melhor oferta nova (a que a página /p/ do
   Mercado Livre mostra para quem clica). O preço com desconto no Pix não vem
   pela API. (Ler /items de outros vendedores é bloqueado para apps.)
4. Grava data/produtos.json (o que o site exibe, com histórico de preços) e
   data/execucao.json (resumo da execução, para diagnóstico).

Uso:  python scripts/atualizar_precos.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.mercadolibre.com"
RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "data" / "catalogo.json"
PRODUTOS = RAIZ / "data" / "produtos.json"
EXECUCAO = RAIZ / "data" / "execucao.json"
HISTORICO_MAX = 60          # pontos guardados por produto
LOTE = 20                   # limite do multiget
PAUSA = 0.12                # segundos entre chamadas (por linha de trabalho)
PARALELO = int(os.environ.get("PARALELO", "6"))  # consultas simultâneas: ~6x mais rápido, menos minutos gastos
UA = "radar-de-preco/1.1 (+github.com/leonardowallace/radar-robo)"
NAVEGADOR = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
NO_ACTIONS = bool(os.environ.get("GITHUB_ACTIONS"))
DIAG: dict = {}  # primeiro erro da API, para diagnóstico em execucao.json


def anotar(nivel: str, msg: str) -> None:
    """Imprime e, no GitHub Actions, vira anotação visível na execução."""
    print(f"::{nivel}::{msg}" if NO_ACTIONS else f"[{nivel}] {msg}")


def agora() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def http(method: str, url: str, token: str | None = None, data: dict | None = None) -> tuple[int, object]:
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", UA)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if body:
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
    for tentativa in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and tentativa < 3:
                time.sleep(2 * (tentativa + 1))  # ML pediu calma: espera e tenta de novo
                continue
            try:
                return e.code, json.loads(e.read() or b"null")
            except json.JSONDecodeError:
                return e.code, None
        except (urllib.error.URLError, TimeoutError):
            if tentativa < 3:
                time.sleep(2 * (tentativa + 1))
                continue
            return 0, None
    return 0, None


# ----------------------------------------------------------------------------- links

ID_RE = [
    re.compile(r"[?&#]wid=(MLB\d+)"),            # links de listas/perfil de afiliado
    re.compile(r"[?&#]item_id[:=%3A]+(MLB\d+)"),  # pdp_filters=item_id:MLB...
    re.compile(r"MLB-?(\d{6,})"),                 # produto.mercadolivre.com.br/MLB-123-...
]


def id_do_texto(texto: str) -> str | None:
    texto = urllib.parse.unquote(texto)
    for rx in ID_RE:
        m = rx.search(texto)
        if m:
            v = m.group(1)
            return v if v.startswith("MLB") else f"MLB{v}"
    return None


PROD_RE = re.compile(r"/p/(MLB\d+)")


def produto_do_texto(texto: str) -> str | None:
    m = PROD_RE.search(urllib.parse.unquote(texto))
    return m.group(1) if m else None


# ----------------------------------------------------------------------------- API

def pegar_token() -> str:
    cid, secret = os.environ.get("ML_CLIENT_ID"), os.environ.get("ML_CLIENT_SECRET")
    if not cid or not secret:
        anotar("error", "faltam ML_CLIENT_ID / ML_CLIENT_SECRET nos Secrets do repositório")
        sys.exit(1)
    # Token de usuário (local/token.json, criado por scripts/autorizar_ml.py) tem prioridade:
    # desde dez/2026 o ML recusa o token de aplicativo na consulta de ofertas.
    arq = Path(__file__).resolve().parent.parent / "local" / "token.json"
    if arq.exists():
        salvo = json.loads(arq.read_text(encoding="utf-8"))
        status, resp = http("POST", f"{API}/oauth/token", data={
            "grant_type": "refresh_token", "client_id": cid, "client_secret": secret,
            "refresh_token": salvo["refresh_token"],
        })
        if status == 200 and isinstance(resp, dict) and resp.get("refresh_token"):
            salvo["refresh_token"] = resp["refresh_token"]  # o ML troca o refresh a cada uso
            arq.write_text(json.dumps(salvo), encoding="utf-8")
            return resp["access_token"]
        anotar("warning", f"token de usuário falhou ({status}); rode local\\autorizar-ml.bat de novo")
    status, resp = http("POST", f"{API}/oauth/token", data={
        "grant_type": "client_credentials", "client_id": cid, "client_secret": secret,
    })
    if status != 200 or not isinstance(resp, dict) or "access_token" not in resp:
        msg = resp.get("message") if isinstance(resp, dict) else resp
        anotar("error", f"token: falha ({status}): {msg}")
        sys.exit(1)
    return resp["access_token"]


def consultar_produto(prod: str, item_id: str | None, token: str) -> dict:
    st, info = http("GET", f"{API}/products/{prod}", token)
    if st != 200 or not isinstance(info, dict):
        return {"erro": st}
    time.sleep(PAUSA)
    # Todas as ofertas do produto (paginado). A página /p/ do Mercado Livre mostra
    # a melhor oferta (buy box), que na prática é a mais barata entre as novas.
    res: list = []
    st_ofertas = None
    for offset in range(0, 200, 50):
        st, ofertas = http("GET", f"{API}/products/{prod}/items?limit=50&offset={offset}", token)
        time.sleep(PAUSA)
        if offset == 0:
            st_ofertas = st
            if st != 200 and isinstance(ofertas, dict) and "erro_exemplo" not in DIAG:
                DIAG["erro_exemplo"] = {"status": st, "produto": prod,
                                         **{k: ofertas.get(k) for k in ("error", "message", "cause", "code")}}
        lote = (ofertas or {}).get("results") if isinstance(ofertas, dict) else None
        if st != 200 or not lote:
            break
        res.extend(lote)
        if offset + 50 >= ((ofertas.get("paging") or {}).get("total") or 0):
            break
    fotos = info.get("pictures") or []
    base = {
        "titulo": info.get("name"),
        "imagem": (fotos[0].get("secure_url") or fotos[0].get("url") or "").replace("http://", "https://") if fotos else None,
    }
    if st_ofertas != 200 and st_ofertas != 404:
        # erro da API (bloqueio, limite, instabilidade) não é "indisponível": mantém o preço anterior
        return {"erro": f"ofertas_{st_ofertas}"}
    melhor = escolher_oferta(res)
    if not melhor:
        return {**base, "status": "inactive", "preco": None}
    do_link = next((o for o in res if o.get("item_id") == item_id), None)
    return {**base, "status": "active", "preco": melhor["price"],
            "preco_original": melhor.get("original_price"),
            "frete_gratis": bool((melhor.get("shipping") or {}).get("free_shipping")),
            "oferta_item": melhor.get("item_id"), "oferta": melhor.get("_nivel"),
            "ofertas": len(res), "preco_anuncio_link": do_link.get("price") if do_link else None,
            "ofertas_top": [
                {"item": o.get("item_id"), "preco": o.get("price"), "de": o.get("original_price"),
                 "cond": o.get("condition"), "loja": o.get("official_store_id"),
                 "envio": (o.get("shipping") or {}).get("logistic_type"),
                 "frete": bool((o.get("shipping") or {}).get("free_shipping")),
                 "tipo": o.get("listing_type_id"), "vendedor": o.get("seller_id")}
                for o in sorted(res, key=lambda o: o.get("price") or 1e12)[:8]]}


def escolher_oferta(res: list) -> dict | None:
    """Escolhe a oferta a exibir — e o link leva exatamente para ela.

    Preferência: produto novo de vendedor confiável (loja oficial ou envio Full);
    entre esses, o menor preço. Depois, novo com frete grátis. Se não houver, afrouxa o filtro.
    """
    def novo(o): return o.get("condition") == "new" and o.get("price")
    def frete(o): return bool((o.get("shipping") or {}).get("free_shipping"))
    def confiavel(o):
        return bool(o.get("official_store_id")) or (o.get("shipping") or {}).get("logistic_type") == "fulfillment"
    niveis = [
        ("loja_oficial_ou_full", lambda o: novo(o) and confiavel(o)),  # frete grátis depende do valor mínimo, não exige
        ("novo_frete_gratis", lambda o: novo(o) and frete(o)),
        ("novo", novo),
    ]
    # Fora de loja oficial/Full, preço muito abaixo do 1º quartil costuma ser
    # anúncio suspeito: fica de fora.
    precos = sorted(o["price"] for o in res if novo(o))
    piso = precos[len(precos) // 4] * 0.75 if len(precos) >= 8 else 0
    for nome, filtro in niveis:
        cand = [o for o in res if filtro(o) and (confiavel(o) or o["price"] >= piso)]
        if cand:
            m = dict(min(cand, key=lambda o: o["price"]))
            m["_nivel"] = nome
            return m
    return None


class _SemRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D401
        return None


def resolver_link(link: str) -> list[str]:
    """Segue os redirecionamentos um a um (guardando o #fragmento de cada um)."""
    abridor = urllib.request.build_opener(_SemRedirect)
    cadeia, url = [link], link
    for _ in range(8):
        req = urllib.request.Request(url, headers={"User-Agent": NAVEGADOR})
        try:
            with abridor.open(req, timeout=30) as r:
                corpo = r.read(400_000).decode("utf-8", "ignore")
                cadeia.append(corpo)  # página final: pode conter /p/MLB... no HTML
                break
        except urllib.error.HTTPError as e:
            destino = e.headers.get("Location")
            if e.code not in (301, 302, 303, 307, 308) or not destino:
                break
            url = urllib.parse.urljoin(url, destino)
            cadeia.append(url)
    return cadeia


def parametros_afiliado(textos: list[str]) -> dict:
    """Pega os parâmetros de afiliado (matt_*) de qualquer URL da cadeia."""
    achados: dict = {}
    for t in textos:
        for m in re.finditer(r"[?&#](matt_[a-z_]+)=([^&#\s\"']*)", urllib.parse.unquote(t)):
            achados.setdefault(m.group(1), m.group(2))
    return {k: v for k, v in achados.items() if v}


def montar_link(prod: str, item: str | None, afiliado: dict) -> str | None:
    """Link canônico que abre exatamente a oferta exibida, com o código de afiliado."""
    if not afiliado.get("matt_tool") or not afiliado.get("matt_word"):
        return None
    q = urllib.parse.urlencode(afiliado)
    if not item:
        return f"https://www.mercadolivre.com.br/p/{prod}?{q}"
    return f"https://www.mercadolivre.com.br/p/{prod}?pdp_filters=item_id%3A{item}&{q}"  # mesmo formato do gerador do ML


PRECO_RE = [
    re.compile(r'itemprop="price"\s+content="([\d.]+)"'),
    re.compile(r'"offers"\s*:\s*\{[^{}]*?"price"\s*:\s*"?([\d.]+)'),
]


def preco_na_pagina(url: str) -> float | None:
    """Lê o preço que a página do Mercado Livre mostra (None se não conseguir)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": NAVEGADOR, "Accept-Language": "pt-BR"})
        with urllib.request.urlopen(req, timeout=8) as r:
            html = r.read(2_000_000).decode("utf-8", "ignore")
    except Exception:  # noqa: BLE001
        return None
    for rx in PRECO_RE:
        m = rx.search(html)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def cartao_do_link_curto(link: str) -> dict:
    """Link curto (meli.la) → página do perfil de afiliado → cartão em destaque.

    É o mesmo cartão que aparece na lista do app: anúncio escolhido, título,
    preço atual, preço "de", frete e foto. Nada de adivinhar o produto.
    """
    cadeia = resolver_link(link)
    html = cadeia[-1] if cadeia and not cadeia[-1].startswith("http") else ""
    afiliado = parametros_afiliado(cadeia)
    if not html:
        return {"erro": "pagina_do_link_indisponivel", "afiliado": afiliado}
    dec = json.JSONDecoder()
    cartoes = []
    for m in re.finditer(r'\{"unique_id":', html):
        try:
            obj, _ = dec.raw_decode(html, m.start())
        except ValueError:
            continue
        cartoes.append(obj)
        if len(cartoes) >= 3:
            break
    if not cartoes:
        return {"erro": "cartao_nao_encontrado", "afiliado": afiliado}
    card = next((c for c in cartoes if "card-featured" in (c.get("metadata") or {}).get("url_fragments", "")), cartoes[0])
    meta = card.get("metadata") or {}
    comp = {c.get("type"): c.get(c.get("type")) for c in card.get("components") or []}
    preco = ((comp.get("price") or {}).get("current_price") or {}).get("value")
    de = ((comp.get("price") or {}).get("previous_price") or {}).get("value")
    titulo = (comp.get("title") or {}).get("text")
    frete = "grátis" in ((comp.get("shipping") or {}).get("text") or "").lower()
    og = re.search(r'property="og:image" content="([^"]+)"', html)
    fotos = (card.get("pictures") or {}).get("pictures") or []
    imagem = og.group(1) if og else (f"https://http2.mlstatic.com/D_NQ_NP_2X_{fotos[0]['id']}-F.webp" if fotos else None)
    url = meta.get("url") or ""
    destino = None
    if url and afiliado.get("matt_tool"):
        base = url if url.startswith("http") else "https://" + url
        q = {k: afiliado[k] for k in ("matt_tool", "matt_word") if k in afiliado}
        if "/p/MLB" in base and meta.get("id"):
            q = {"pdp_filters": f"item_id:{meta['id']}", **q}  # abre o anúncio escolhido, não outro vendedor
        destino = base + ("&" if "?" in base else "?") + urllib.parse.urlencode(q)
    return {
        "item_id": meta.get("id"), "titulo": titulo, "imagem": imagem,
        "status": "active" if preco is not None else "inactive",
        "preco": preco, "preco_original": de if de and preco and de > preco else None,
        "frete_gratis": frete, "oferta": "cartao_do_link", "afiliado": afiliado,
        "link_oferta": destino or link,
    }


def main() -> None:
    catalogo = json.loads(CATALOGO.read_text(encoding="utf-8")) if CATALOGO.exists() else []
    anteriores = {p["link"]: p for p in json.loads(PRODUTOS.read_text(encoding="utf-8"))} if PRODUTOS.exists() else {}
    quando = agora()

    entradas = [c for c in catalogo if c.get("link") and c.get("ativo", True)]
    for c in entradas:
        prev = anteriores.get(c["link"], {})
        c["_prod"] = c.get("produto_id") or prev.get("produto_id") or produto_do_texto(c["link"])
        c["_id"] = c.get("item_id") or prev.get("item_id") or id_do_texto(c["link"])
        c["_afiliado"] = prev.get("afiliado") or parametros_afiliado([c["link"]])
        c["_curto"] = "meli.la/" in c["link"]
        if not c["_curto"] and not c["_prod"]:
            anotar("warning", f"link sem página de produto de catálogo (/p/MLB…): {c['link'][:90]}")

    resultado: dict = {}

    def do_curto(c: dict) -> dict:
        try:
            r = cartao_do_link_curto(c["link"])
        except Exception as exc:  # noqa: BLE001
            r = {"erro": repr(exc)[:80]}
        time.sleep(PAUSA)
        return r

    curtos = [c for c in entradas if c["_curto"]]
    with ThreadPoolExecutor(max_workers=PARALELO) as pool:
        for c, r in zip(curtos, pool.map(do_curto, curtos)):
            if "erro" in r:
                anotar("warning", f"link curto sem cartão legível ({r['erro']}): {c['link']}")
            else:
                c["_id"], c["_prod"], c["_afiliado"] = r["item_id"], None, r.get("afiliado") or c["_afiliado"]
            resultado[c["link"]] = r
    pendentes = [c for c in entradas if not c["_curto"] and c["_prod"]]
    metodo = f"cartão do link curto + catálogo (/products), {PARALELO} em paralelo"
    if pendentes:
        token = pegar_token()

        def do_prod(c: dict) -> dict:
            try:
                return consultar_produto(c["_prod"], c["_id"], token)
            except Exception as exc:  # noqa: BLE001
                return {"erro": repr(exc)[:80]}

        with ThreadPoolExecutor(max_workers=PARALELO) as pool:
            for c, r in zip(pendentes, pool.map(do_prod, pendentes)):
                resultado[c["link"]] = r

    produtos, ok, fora, falhas = [], 0, 0, 0
    for c in entradas:
        prev = anteriores.get(c["link"], {})
        p = {
            "link": c["link"],
            "item_id": c["_id"],
            "produto_id": c["_prod"],
            "categoria": c.get("categoria", "outros"),
            "destaque": bool(c.get("destaque")),
            "titulo": c.get("titulo") or (prev.get("titulo") if prev.get("item_id") == c["_id"] else None),
            "imagem": c.get("imagem") or (prev.get("imagem") if prev.get("item_id") == c["_id"] else None),
            "preco": prev.get("preco"),
            "preco_original": prev.get("preco_original"),
            "disponivel": prev.get("disponivel", False),
            "verificado_em": prev.get("verificado_em"),
            "adicionado_em": prev.get("adicionado_em") or quando[:10],
            "historico": prev.get("historico", []) if prev.get("item_id") == c["_id"] else [],
        }
        r = resultado.get(c["link"])
        if not r or "erro" in r:
            falhas += 1
            p["ultimo_erro"] = (r or {}).get("erro", "sem_produto_de_catalogo")
        else:
            if not c.get("titulo") and r.get("titulo"):
                p["titulo"] = r["titulo"]
            if not c.get("imagem") and r.get("imagem"):
                p["imagem"] = r["imagem"]
            ativo = r.get("status") == "active" and r.get("preco") is not None
            p.update({"preco": r.get("preco"), "preco_original": r.get("preco_original"),
                      "disponivel": ativo, "verificado_em": quando,
                      "frete_gratis": r.get("frete_gratis", False), "oferta": r.get("oferta"),
                      "ofertas": r.get("ofertas"), "ofertas_top": r.get("ofertas_top"),
                      "preco_anuncio_link": r.get("preco_anuncio_link"),
                      "afiliado": c["_afiliado"] or None,
                      "link_oferta": r.get("link_oferta") or montar_link(c["_prod"], r.get("oferta_item"), c["_afiliado"]) or c["link"]})
            if ativo and r.get("preco") is not None:
                if not p["historico"] or p["historico"][-1][1] != r["preco"]:
                    p["historico"].append([quando, r["preco"]])
                p["historico"] = p["historico"][-HISTORICO_MAX:]
                ok += 1
            else:
                fora += 1
        produtos.append(p)

    PRODUTOS.parent.mkdir(parents=True, exist_ok=True)
    PRODUTOS.write_text(json.dumps(produtos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    resumo = {"executado_em": quando, "metodo": metodo, "cadastrados": len(entradas),
              "atualizados": ok, "indisponiveis": fora, "falhas": falhas,
              "pelo_cartao": sum(1 for p in produtos if p.get("oferta") == "cartao_do_link"),
              "sem_afiliado": sum(1 for p in produtos if not (p.get("afiliado") or {}).get("matt_tool"))}
    EXECUCAO.write_text(json.dumps(resumo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    erros = {}
    for p in produtos:
        if p.get("ultimo_erro") is not None:
            erros[str(p["ultimo_erro"])] = erros.get(str(p["ultimo_erro"]), 0) + 1
    resumo["erros"] = erros
    if DIAG:
        resumo["diagnostico"] = DIAG
    EXECUCAO.write_text(json.dumps(resumo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    anotar("notice", "radar: " + json.dumps(resumo, ensure_ascii=False))
    if entradas and ok == 0:
        anotar("error", "nenhum preço atualizado — ver data/execucao.json")
        sys.exit(1)


if __name__ == "__main__":
    main()
