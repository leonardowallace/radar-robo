"""Descobre produtos para a vitrine: mais vendidos do Mercado Livre por tema.

Para cada tema, acha as categorias do ML (domain_discovery), pega os mais
vendidos de cada uma (/highlights) e fica só com produtos de catálogo que têm
oferta nova de loja oficial ou envio Full. O link já sai com o código de
afiliado e com a oferta fixada. Grava em data/catalogo.json (origem "radar").

Modos (variável MODO):
  meta    completa cada tema até META_POR_TEMA produtos do radar (padrão)
  diario  adiciona POR_DIA produtos novos em cada tema (rotina da madrugada)
  busca   adiciona até QTD produtos de uma busca específica (BUSCA) no tema TEMA;
          números da busca ("24 cores") precisam aparecer no nome do produto

Quando os mais vendidos de uma categoria acabam, segue pela busca de catálogo
(/products/search), página a página, para continuar achando produtos novos.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))
import atualizar_precos as a  # noqa: E402


def http(method: str, url: str, token: str | None = None, data: dict | None = None) -> tuple[int, object]:
    """a.http com novas tentativas: uma conexão resetada pelo ML não derruba a rodada inteira."""
    for tentativa in range(3):
        try:
            return a.http(method, url, token, data)
        except (OSError, TimeoutError) as e:  # URLError, ConnectionResetError, timeout
            print(f"  falha de rede ({e}); tentativa {tentativa + 1}/3", flush=True)
            time.sleep(5 * (tentativa + 1))
    return 0, None

AFILIADO = {"matt_tool": "55704581", "matt_word": "rodriguesleonardo2022060705062"}
META = int(os.environ.get("META_POR_TEMA", "70"))
MODO = os.environ.get("MODO", "meta")
POR_DIA = int(os.environ.get("POR_DIA", "20"))
BUSCA = os.environ.get("BUSCA", "").strip()
TEMA_BUSCA = os.environ.get("TEMA", "").strip()
QTD = int(os.environ.get("QTD", "5") or 5)
PRECO_MAX = 6000
# o job tem 90 min: a descoberta para em PRAZO_MIN para sobrar tempo à atualização de preços
# (em 03/11, 04/11 e 07/11 o job estourou o limite e perdeu tudo, porque só gravava no fim)
PRAZO_MIN = float(os.environ.get("PRAZO_MIN", "70"))
LIMITE_TOTAL = int(os.environ.get("LIMITE_TOTAL", "1000"))  # mesmo teto da poda: no teto não adianta descobrir mais
INICIO = time.monotonic()


def sem_tempo() -> bool:
    return time.monotonic() - INICIO > PRAZO_MIN * 60
TEMAS = {
    "natal": ["árvore de natal", "pisca pisca natal", "enfeites de natal", "bolas de natal",
              "guirlanda de natal", "presépio", "papai noel decorativo", "toalha de mesa natal",
              "cortina de luz led", "meia de natal", "fantasia papai noel", "caixa de presente"],
    "casa": ["air fryer", "jogo de panelas", "aspirador robô", "jogo de cama casal", "toalha de banho",
             "cafeteira", "organizador de cozinha", "potes herméticos", "luminária de mesa",
             "ventilador", "liquidificador", "jogo de facas", "tapete sala", "mop giratório"],
    "tecnologia": ["fone de ouvido bluetooth", "smartwatch", "carregador turbo", "power bank",
                   "teclado gamer", "mouse sem fio", "caixa de som bluetooth", "ssd",
                   "echo dot", "câmera wifi", "roteador wifi", "tablet", "smart tv", "headset gamer"],
    "ferramentas": ["parafusadeira", "furadeira de impacto", "jogo de chaves", "caixa de ferramentas",
                    "serra tico tico", "lavadora de alta pressão", "esmerilhadeira", "trena laser",
                    "kit de brocas", "alicate", "compressor de ar", "escada alumínio"],
    "moda-beleza": ["perfume masculino", "perfume feminino", "secador de cabelo", "prancha de cabelo",
                    "barbeador elétrico", "kit maquiagem", "protetor solar", "relógio masculino",
                    "mochila", "tênis", "óculos de sol", "hidratante corporal"],
    "saude-esportes": ["creatina", "whey protein", "garrafa térmica", "bicicleta ergométrica",
                       "halteres", "tapete de yoga", "balança digital", "massageador",
                       "esteira elétrica", "medidor de pressão", "corda de pular", "patinete elétrico"],
    "lazer-kids": ["lego", "boneca", "carrinho de controle remoto", "jogo de tabuleiro", "quebra cabeça",
                   "pelúcia", "brinquedo educativo", "piscina inflável", "patinete infantil",
                   "drone", "massinha de modelar", "bicicleta infantil"],
    "arte-pintura": ["tinta acrílica", "tela para pintura", "kit de pincéis para pintura", "cavalete de mesa",
                     "paleta de tintas", "tinta guache", "tinta a óleo para artistas", "aquarela",
                     "caneta posca", "verniz acrílico para artesanato", "kit pintura em tela", "bloco de papel para aquarela"],
}


def categorias_do_tema(termos: list[str], token: str) -> list[str]:
    cats: list[str] = []
    for t in termos:
        st, r = http("GET", f"{a.API}/sites/MLB/domain_discovery/search?limit=3&q={urllib.parse.quote(t)}", token)
        time.sleep(a.PAUSA)
        for d in (r or []) if st == 200 else []:
            if d.get("category_id") and d["category_id"] not in cats:
                cats.append(d["category_id"])
    return cats


def mais_vendidos(cat: str, token: str) -> list[str]:
    st, r = http("GET", f"{a.API}/highlights/MLB/category/{cat}", token)
    time.sleep(a.PAUSA)
    if st != 200 or not isinstance(r, dict):
        return []
    return [c["id"] for c in r.get("content") or [] if c.get("type") == "PRODUCT"]


def busca_catalogo(termo: str, offset: int, token: str) -> list[str]:
    q = urllib.parse.quote(termo)
    st, r = http("GET", f"{a.API}/products/search?status=active&site_id=MLB&q={q}&limit=20&offset={offset}", token)
    time.sleep(a.PAUSA)
    if st != 200 or not isinstance(r, dict):
        return []
    return [x["id"] for x in r.get("results") or [] if x.get("id")]


FILTRO_TITULO = {  # o tema precisa aparecer no nome (evita "cortina blackout" em Natal)
    "arte-pintura": re.compile(r"tinta|tela|pincel|pinc[eé]is|cavalete|paleta|aquarela|guache|acr[ií]lic|[oó]leo|posca|canvas|verniz|pastel|nanquim|bastidor|esp[aá]tula|kit.*pintura|pintura", re.I),
    "natal": re.compile(r"natal|natalin|noel|pisca|árvore|arvore|guirlanda|presépio|presepio|festão|festao|enfeite|bola|neve|rena|pinheiro|estrela|anjo|quebra.?nozes|fio fada|cordão de luz|cordao de luz|luzes|led|meia|gorro|panetone|ceia", re.I),
}
# fora do tema mesmo passando no filtro acima (ex.: bolsa de drone veio por "mochila")
EXCLUIR = {
    "moda-beleza": re.compile(r"drone|\bdji\b", re.I),
    # painel/plafon de LED é iluminação de casa, não tecnologia (entrou em 28/10 e de novo em 29/10)
    "tecnologia": re.compile(r"painel (de )?led|plafon", re.I),
    # lâmina de roçadeira entrou em casa em 30/10 e 31/10 (é ferramenta; já existe lá)
    "casa": re.compile(r"ro[cç]adeira|(fritadeira|liquidificador) industrial", re.I),
    "ferramentas": re.compile(r"btus|embraco|\br-?(22|134|410)", re.I),  # compressor de geladeira/ar-condicionado
    # balança de cozinha/industrial e tapete vinham em saude-esportes por "balança"/"passadeira"
    # "medidor de pressão" trazia calibrador de pneu, manômetro e balança de gancho
    "saude-esportes": re.compile(r"bagagem|cozinha|para alimentos|confeitaria|guindaste|industrial|comercial|tapete|passadeira|toledo|\bpneus?\b|paralama|compat[ií]vel|calibrador|man[oô]metro|c[aâ]mbio|gancho|suspensa|\bpsi\b|balan[cç]a digital de m[aã]o|computadora|\bdb9\b|precis[aã]o 1g|fun[cç][aã]o tara", re.I),
    # tinta de parede/automotiva não é material de arte
    "arte-pintura": re.compile(r"plumatek|suvinil|coralit|\bcoral\b|parede|l[aá]tex|esmalte|automotiv|spray|galão|galao|3[,.]6 ?l|18 ?l|rolo de pintura|\brolo\b|pistola|trincha (para pintura|m[eé]dia)|trinchas? pro\b|flip.?chart|quadro branco|broxa|mineral|\busp\b|bandeja|para interior|contra sol|madeira com a[cç][aã]o|tingidor|cimento|n[aã]o respinga|porta.?retrato|caneca|recorte de pintura|pad (para|de) recorte|maquiagem|sombras?\b|blush|kabuki|capilar|cabelo|masterprint|^kit marca.?texto|beauty|boca rosa|casamento|recep[cç][aã]o|evento|\bobra\b(?! de arte)|apoio|escrit[oó]rio|industrial|fundo fotogr|\bnail\b|\bunhas?\b|mesa cavalete|estante|\bfesta\b|lousa|display de ch[aã]o", re.I),  # mesa de escritório "cavalete" (30/10 e 02/11); decoração de festa
    # bicicleta adulta entra por "bicicleta infantil" (várias desde 25/10)
    "lazer-kids": re.compile(r"mountain bike|\baro (26|27|29)\b", re.I),
}
# produto para pet entra por "pelúcia", "suplemento", "vitamina"... não é do público da vitrine
PET = re.compile(r"cachorro|\bc[aã]es\b|\bgatos?\b|\bpet\b|para animais|vetnil|veterin|bol?vinos?|su[ií]nos|equinos?|\bcavalos?\b|carrapat|pour on", re.I)


# removidos na revisão: sem isto voltam no dia seguinte, porque saem do catálogo e de vistos (6 voltaram em 03/11)
REMOVIDOS = {
    "MLB15839764", "MLB17003267", "MLB19934233", "MLB24688034", "MLB25269678",
    "MLB25825660", "MLB26738225", "MLB30908286", "MLB35854634", "MLB35992113",
    "MLB38068121", "MLB38876841", "MLB38892067", "MLB44667274", "MLB48997892",
    "MLB56654849", "MLB58883034", "MLB59068183", "MLB63140572", "MLB68831901",
    "MLB70635547", "MLB72351980", "MLB75300139", "MLB78787309", "MLB80244684",
    "MLB18436963", "MLB35830249", "MLB36663134", "MLB44540032", "MLB62150497",
    "MLB62815399", "MLB44411333", "MLB20850993", "MLB51986596", "MLB42181531",
    "MLB78747838",
    "MLB25327175", "MLB24233730", "MLB74911356", "MLB65520292",
}

INFANTIL = re.compile(r"juvenil|brinquedo|de mentira|faz de conta|mini cozinha|cozinhinha|infantil|beb[eê]|ber[çc]o|\bbuba\b|\bkids\b|para crian[cç]as", re.I)
SABORES = re.compile(r"\b(sabor|chocolate|morango|baunilha|cookies?|banana|coco|caramelo|natural|neutro|frutas vermelhas|lim[aã]o|maracuj[aá]|uva)\b")  # whey em outro sabor
CORES = re.compile(r"\b(cor|preto|preta|branco|branca|azul|bebe|rosa|verde|vermelho|vermelha|cinza|bege|roxo|roxa|marrom|amarelo|laranja|dourado|prata|creme|pink|grafite|black|white|marinho|palha|caqui|salmao|claro|clara|escuro|escura|bandeira|folha|ultramar|cobalto|cadmio|violeta|magenta|lilas|vinho|turquesa|jeans|areia)\b")
# mesmo brinquedo em outro modelo/personagem (telefone musical Abelha/Sereia/Unicórnio/Pônei, tabuleiro Mickey/Minnie, patinete Menino/Menina)
VARIANTES = re.compile(r"\b(menino|menina|unicornio|ponei|sereia|abelha|dinossauro|mickey|minnie)\b")
NOMES_VISTOS: set[str] = set()


def chave_nome(nome: str) -> str:
    """Primeiras 10 palavras do nome, sem acento, pontuação e cor: pega a mesma coisa em outra cor."""
    t = unicodedata.normalize("NFKD", nome.lower()).encode("ascii", "ignore").decode()
    t = VARIANTES.sub(" ", SABORES.sub(" ", CORES.sub(" ", re.sub(r"[^a-z0-9 ]", "", t))))
    # Posca: cada cor vem com nome diferente ("Maçã Verde", "Lavanda"...); o modelo (pc5m, pc1mr) é a chave
    if "posca" in t and (m := re.search(r"\bpcf? ?\d+[a-z]*\b", t)):  # "PCF-350" e "Pcf 350" são o mesmo modelo
        return "posca " + m.group().replace(" ", "")
    # guache/têmpera e tinta a óleo: a mesma marca e volume em outra cor é o mesmo produto ("Payne's Grey", "Azul Celeste")
    tipo = "oleo" if re.search(r"\boleo\b", t) else "guache" if re.search(r"\b(guache|tempera)\b", t) else None
    if tipo and (marca := re.search(r"\b(acrilex|corfix|maimeri|maripel|giotto)\b", t)) and (vol := re.search(r"\b(\d+) ?ml\b", t)):
        return f"tinta {tipo} {marca.group()} {vol.group(1)}ml"
    # sem ordem: "Guache Verde 500ml Acrilex" e "Guache Acrilex Violeta 500ml" dão a mesma chave
    return " ".join(sorted(set(t.split()[:10])))


def tema_do_produto(tema: str, prod: str, token: str) -> str | None:
    """Confere o nome: devolve o tema certo (infantil/brinquedo → lazer-kids) ou None."""
    st, info = http("GET", f"{a.API}/products/{prod}", token)
    time.sleep(a.PAUSA)
    nome = (info or {}).get("name") or "" if st == 200 and isinstance(info, dict) else ""
    if not nome:
        return None
    rx = FILTRO_TITULO.get(tema)
    if rx and not rx.search(nome):
        return None
    if MODO == "busca":  # "tinta acrílica 24 cores" → o nome precisa ter "24"
        for num in re.findall(r"\d+", BUSCA):
            if not re.search(rf"(?<!\d){num}(?!\d)", nome):
                return None
    if PET.search(nome) or (EXCLUIR.get(tema) and EXCLUIR[tema].search(nome)):
        return None
    if chave_nome(nome) in NOMES_VISTOS:  # mesmo produto em outra cor/variação
        return None
    NOMES_VISTOS.add(chave_nome(nome))
    if tema not in ("lazer-kids", "natal", "arte-pintura") and INFANTIL.search(nome):
        return "lazer-kids"
    return tema


def oferta_confiavel(prod: str, token: str) -> dict | None:
    res = []
    for offset in (0, 50):
        st, r = http("GET", f"{a.API}/products/{prod}/items?limit=50&offset={offset}", token)
        time.sleep(a.PAUSA)
        lote = (r or {}).get("results") if isinstance(r, dict) else None
        if st != 200 or not lote:
            break
        res.extend(lote)
    m = a.escolher_oferta(res)
    if not m or m.get("_nivel") != "loja_oficial_ou_full" or m["price"] > PRECO_MAX:
        return None
    return m


def main() -> None:
    catalogo = json.loads(a.CATALOGO.read_text(encoding="utf-8")) if a.CATALOGO.exists() else []
    vistos = {a.produto_do_texto(c["link"]) for c in catalogo} | REMOVIDOS
    produtos_antigos = json.loads(a.PRODUTOS.read_text(encoding="utf-8")) if a.PRODUTOS.exists() else []
    vistos |= {p.get("produto_id") for p in produtos_antigos}
    podados = a.CATALOGO.parent / "podados.json"  # cortados pela poda por desconto: não voltam
    if podados.exists():
        pod = json.loads(podados.read_text(encoding="utf-8"))
        vistos |= set(pod)  # id → data da poda (a poda já limpa a quarentena vencida)
    NOMES_VISTOS.update(chave_nome(p["titulo"]) for p in produtos_antigos if p.get("titulo"))
    token = a.pegar_token()
    novos = 0
    temas = TEMAS.items()
    if MODO == "busca":
        if not BUSCA or TEMA_BUSCA not in TEMAS:
            a.anotar("error", f"busca: informe BUSCA e um TEMA válido ({', '.join(TEMAS)})")
            sys.exit(1)
        temas = [(TEMA_BUSCA, [BUSCA])]
    for tema, termos in temas:
        if MODO != "busca" and len(catalogo) >= LIMITE_TOTAL:
            a.anotar("notice", f"descoberta: catálogo no teto ({len(catalogo)}/{LIMITE_TOTAL}); nada a descobrir")
            break
        ja = sum(1 for c in catalogo if c.get("categoria") == tema and c.get("origem") == "radar")
        # diario: completa só até POR_DIA no dia (o cron atrasado + um disparo manual não dobram o lote)
        hoje = sum(1 for c in catalogo if c.get("categoria") == tema and c.get("origem") == "radar"
                   and c.get("adicionado_em") == a.agora()[:10])
        falta = QTD if MODO == "busca" else POR_DIA - hoje if MODO == "diario" else META - ja
        if falta <= 0:
            continue
        add = 0

        def tentar(prod: str) -> bool:
            nonlocal add
            if add >= falta or prod in vistos or sem_tempo():
                return False
            vistos.add(prod)
            tema_certo = tema_do_produto(tema, prod, token)
            if not tema_certo:
                return False
            m = oferta_confiavel(prod, token)
            if not m:
                return False
            catalogo.append({"categoria": tema_certo, "link": a.montar_link(prod, m["item_id"], AFILIADO),
                             "destaque": False, "origem": "radar", "adicionado_em": a.agora()[:10]})
            add += 1
            return True

        # 1) mais vendidos de cada categoria, alternando as categorias
        #    (na busca específica vai direto à busca de catálogo: os mais vendidos da categoria são genéricos)
        cats = [] if MODO == "busca" else categorias_do_tema(termos, token)
        filas = [mais_vendidos(c, token) for c in cats]
        for rodada in range(max((len(f) for f in filas), default=0)):
            for fila in filas:
                if rodada < len(fila):
                    tentar(fila[rodada])
            if add >= falta or sem_tempo():
                break
        # 2) se faltou, busca de catálogo por termo, páginas cada vez mais fundas
        offset = 0
        while add < falta and offset < 400 and not sem_tempo():
            achou = False
            for t in termos:
                for prod in busca_catalogo(t, offset, token):
                    achou = True
                    if tentar(prod) and add >= falta:
                        break
                if add >= falta or sem_tempo():
                    break
            if not achou:
                break
            offset += 20
        novos += add
        a.anotar("notice", f"descoberta: {tema}: +{add} produtos ({len(cats)} categorias)")
        # grava a cada tema: se o job for cancelado, o passo "Salvar" ainda guarda o que já entrou
        a.CATALOGO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if sem_tempo():
            a.anotar("warning", f"descoberta: prazo de {PRAZO_MIN:.0f} min atingido em {tema}; o restante fica para a próxima rodada")
            break
    a.CATALOGO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    a.anotar("notice", f"descoberta: {novos} produtos novos; catálogo com {len(catalogo)}")


if __name__ == "__main__":
    main()
