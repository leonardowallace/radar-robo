# Reserva local (plano D)

Fica **desligada**. Use só se o GitHub Actions parar.

1. Clonar uma vez: `git clone https://github.com/leonardowallace/radar-robo` em `Documentos\radar-robo`.
2. Criar `Documentos\radar-robo\.env` (no Bloco de Notas) com duas linhas: `ML_CLIENT_ID=...` e `ML_CLIENT_SECRET=...` (os mesmos dos Secrets). Esse arquivo não sobe para o GitHub.
3. Testar: dois cliques em `local\rodar-local.bat` (`rodar-local.bat -Descobrir` também busca produtos novos).
4. Automático: `ligar-reserva.bat` (2x por dia). Para voltar ao normal: `desligar-reserva.bat`.

Log da última execução: `local\ultimo-log.txt` (não sobe para o GitHub).
