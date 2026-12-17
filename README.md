# Radar de Preço · robô

Robô que mantém a vitrine do [Radar de Preço](https://radar.kotsu.com.br) atualizada. Desde dez/2026 a vitrine mostra os **mais vendidos de cada categoria** do Mercado Livre, escolhidos todo dia pela API oficial (`scripts/curar_vitrine.py`), sem preço: o ML passou a bloquear a consulta de ofertas para este app. Os scripts de preço continuam aqui para quando o app for certificado.

- `data/catalogo.json` — produtos cadastrados (o painel do site edita este arquivo).
- `data/produtos.json` — preços, fotos e histórico, gerados pelo robô.
- `data/vitrine.json` — o que o site exibe. `data/saude.json` — resumo da última execução.
- `scripts/` — descoberta, preços, poda e montagem da vitrine. Só biblioteca padrão do Python.
- `local/` — reserva para rodar no PC se o GitHub Actions falhar.

Segredos (Settings → Secrets and variables → Actions): `ML_CLIENT_ID`, `ML_CLIENT_SECRET`. Nada sensível fica no código.

Como afiliado do Mercado Livre, o Radar recebe comissão por compras feitas pelos links, sem custo extra para quem compra.
