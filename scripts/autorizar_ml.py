"""Autoriza o app do Radar de Preço com a SUA conta do Mercado Livre (uma vez só).

Desde dez/2026 o ML recusa o token "de aplicativo" (client_credentials) na consulta de
ofertas (/products/{id}/items → 403 PA_UNAUTHORIZED_RESULT_FROM_POLICIES). Com o token
de usuário a consulta volta a funcionar. Este script:
  1. abre a página de autorização do ML no navegador;
  2. você entra, autoriza e copia o endereço da página para onde o ML te mandar;
  3. troca o código pelo token e salva o refresh_token em local/token.json (fica só no PC);
  4. testa a consulta de ofertas e diz se passou.
Uso: python scripts/autorizar_ml.py   (ou local\\autorizar-ml.bat)
"""
import base64
import hashlib
import json
import secrets
import os
import sys
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ENV = RAIZ / ".env"
TOKEN = RAIZ / "local" / "token.json"
API = "https://api.mercadolibre.com"


def ler_env() -> dict:
    d = {}
    if ENV.exists():
        for linha in ENV.read_text(encoding="utf-8-sig").splitlines():
            if "=" in linha and not linha.strip().startswith("#"):
                k, v = linha.split("=", 1)
                d[k.strip()] = v.strip().strip('"')
    return d


def gravar_env(chave: str, valor: str) -> None:
    linhas = ENV.read_text(encoding="utf-8-sig").splitlines() if ENV.exists() else []
    linhas = [l for l in linhas if not l.startswith(chave + "=")] + [f"{chave}={valor}"]
    ENV.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def post_token(dados: dict) -> dict:
    req = urllib.request.Request(f"{API}/oauth/token", data=urllib.parse.urlencode(dados).encode(),
                                 headers={"Accept": "application/json",
                                          "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {"erro": e.code, "detalhe": e.read().decode(errors="replace")[:300]}


def main() -> None:
    env = ler_env()
    cid, secret = env.get("ML_CLIENT_ID"), env.get("ML_CLIENT_SECRET")
    if not cid or not secret:
        sys.exit("Falta ML_CLIENT_ID / ML_CLIENT_SECRET no arquivo .env")
    redirect = env.get("ML_REDIRECT_URI")
    if not redirect:
        print("No ML Developers > Minhas aplicações > Radar de Preço > Editar, copie a 'URI de redirect'")
        print("(é um endereço https, por exemplo https://radar.kotsu.com.br).")
        redirect = input("Cole a URI de redirect aqui e aperte Enter: ").strip()
        gravar_env("ML_REDIRECT_URI", redirect)
    # PKCE (recomendado pelo ML e exigido quando ligado no app): segredo de uso único por autorização
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    url = ("https://auth.mercadolivre.com.br/authorization?" +
           urllib.parse.urlencode({"response_type": "code", "client_id": cid, "redirect_uri": redirect,
                                   "code_challenge": challenge, "code_challenge_method": "S256"}))
    print("\nAbrindo a autorização no navegador. Entre na sua conta e clique em Permitir.")
    print("Depois o ML leva você para o endereço de redirect (a página pode até dar erro, tudo bem).")
    webbrowser.open(url)
    volta = input("\nCopie o ENDEREÇO COMPLETO da barra do navegador e cole aqui: ").strip()
    code = urllib.parse.parse_qs(urllib.parse.urlparse(volta).query).get("code", [volta])[0]
    resp = post_token({"grant_type": "authorization_code", "client_id": cid, "client_secret": secret,
                       "code": code, "redirect_uri": redirect, "code_verifier": verifier})
    if "access_token" not in resp:
        # nunca imprimir tokens: só o código e a mensagem do erro
        sys.exit(f"Não deu certo a troca do código: {resp.get('erro')} {str(resp.get('detalhe'))[:200]}")
    if "refresh_token" in resp:
        TOKEN.write_text(json.dumps({"refresh_token": resp["refresh_token"], "user_id": resp.get("user_id")}),
                         encoding="utf-8")
        print("Token salvo em local/token.json (não sobe para o GitHub).")
    else:
        print("ATENÇÃO: o ML não mandou refresh token. No ML Developers > Radar de Preço > Editar,")
        print("marque o fluxo 'Refresh Token' (e 'offline_access', se aparecer), salve e rode este .bat de novo.")
    req = urllib.request.Request(f"{API}/products/MLB75984863/items?limit=1",
                                 headers={"Authorization": f"Bearer {resp['access_token']}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"TESTE OK ({r.status}): a consulta de ofertas voltou a funcionar.")
    except urllib.error.HTTPError as e:
        print(f"TESTE FALHOU ({e.code}): {e.read().decode(errors='replace')[:200]}")


if __name__ == "__main__":
    main()
