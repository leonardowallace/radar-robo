# Radar de Preço · robô

Robô que mantém a vitrine do [Radar de Preço](https://radar.kotsu.com.br) atualizada: descobre ofertas do Mercado Livre pela API oficial, confere os preços 4 vezes por dia e fica só com os maiores descontos de cada categoria (até 1.000 produtos).

- `data/catalogo.json` — produtos cadastrados (o painel do site edita este arquivo).
- `data/produtos.json` — preços, fotos e histórico, gerados pelo robô.
- `data/vitrine.json` — o que o site exibe. `data/saude.json` — resumo da última execução.
- `scripts/` — descoberta, preços, poda e montagem da vitrine. Só biblioteca padrão do Python.
- `local/` — reserva para rodar no PC se o GitHub Actions falhar.

Segredos (Settings → Secrets and variables → Actions): `ML_CLIENT_ID`, `ML_CLIENT_SECRET`. Nada sensível fica no código.

Como afiliado do Mercado Livre, o Radar recebe comissão por compras feitas pelos links, sem custo extra para quem compra.
