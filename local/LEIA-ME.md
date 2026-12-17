# Motor local do Radar (PC)

Desde 17/12/2026 o PC é o motor do robô: o Mercado Livre passou a exigir o token da SUA conta na consulta de ofertas, e esse token fica só aqui (`local/token.json`, nunca sobe para o GitHub). O GitHub guarda o código e os dados; o site lê os dados de lá.

1. `.env` na raiz com `ML_CLIENT_ID=...` e `ML_CLIENT_SECRET=...` (já criado pelo instalador).
2. `autorizar-ml.bat` — uma vez: autoriza o app com a sua conta do ML e testa a consulta. Repita só se o log disser "token de usuário falhou".
3. `rodar-local.bat` — roda uma atualização agora (`rodar-local.bat -Descobrir` também busca produtos novos).
4. `ligar-reserva.bat` — agenda no Windows: preços a cada 6 h e busca diária às 03:25. `desligar-reserva.bat` desfaz.

Log da última execução: `local\ultimo-log.txt`.
