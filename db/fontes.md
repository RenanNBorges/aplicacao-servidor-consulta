# Fontes dos dados

Os dados são do Portal Brasileiro de Dados Abertos (dados.gov.br),
conjuntos de Gestão de Pessoas do Executivo Federal, publicados todo mês
pelo Portal da Transparência:

- Aposentados:
  https://dados.gov.br/dados/conjuntos-dados/gestao-de-pessoas-executivo-federal--aposentados
- Carreiras/Cargos:
  https://dados.gov.br/dados/conjuntos-dados/gestao-de-pessoas-executivo-federal---carreiras--cargos
- Download dos arquivos mensais:
  https://portaldatransparencia.gov.br/download-de-dados/servidores

## Arquivos em db/raw_data/

Os arquivos brutos não vão para o git. Baixa do Portal da Transparência
e coloca em `db/raw_data/`:

- Ativos, só agosto/2026: `CARREIRA_082026.txt`
- Aposentados, um por mês, janeiro a novembro/2026:
  `APOSENTADOS_012026_FULL.csv`, `APOSENTADOS_022026_FULL.csv`, ...,
  `APOSENTADOS_112026_FULL.csv`

O script espera o padrão `APOSENTADOS_MM2026*.csv`, com MM de 01 a 11.
Dezembro/2026 ainda não estava publicado em 07/12/2026.

Falta baixar: os meses de aposentados de jan a nov/2026, menos maio.
Hoje o repositório só tem maio/2026 (`APOSENTADOS_052026_FULL.csv`) e
os ativos de agosto/2026.

## Volume

Um mês de aposentados (maio/2026) tem 398.930 linhas. Onze meses dão
uns 4,4 milhões de linhas de remuneração, fora os ativos (1.092.160
linhas só em ago/2026). Antes de importar tudo, confere se cabe no
plano Free do Neon. Separar as tabelas diminui a repetição de texto,
mas a remuneração continua sendo uma linha por vínculo e mês.
