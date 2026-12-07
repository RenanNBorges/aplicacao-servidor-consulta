# Fontes dos dados

Os dados vêm do Portal Brasileiro de Dados Abertos (dados.gov.br),
conjuntos de Gestão de Pessoas do Executivo Federal, publicados
mensalmente pelo Portal da Transparência do Governo Federal:

- Gestão de Pessoas do Executivo Federal — Aposentados:
  https://dados.gov.br/dados/conjuntos-dados/gestao-de-pessoas-executivo-federal--aposentados
- Gestão de Pessoas do Executivo Federal — Carreiras/Cargos:
  https://dados.gov.br/dados/conjuntos-dados/gestao-de-pessoas-executivo-federal---carreiras--cargos
- Download dos arquivos mensais (Servidores, Ativos e Inativos, e Pensionistas):
  https://portaldatransparencia.gov.br/download-de-dados/servidores

## Arquivos esperados em db/raw_data/

Os arquivos brutos não são versionados (ver .gitignore) e devem ser
baixados do Portal da Transparência e colocados em `db/raw_data/`:

- Ativos, só agosto/2026: `CARREIRA_082026.txt`
- Aposentados, um arquivo por mês, janeiro a novembro/2026:
  `APOSENTADOS_012026_FULL.csv`, `APOSENTADOS_022026_FULL.csv`, ...,
  `APOSENTADOS_112026_FULL.csv`

O padrão esperado pelo script é `APOSENTADOS_MM2026*.csv`, com MM de
01 a 11. Dezembro/2026 ainda não estava publicado em 07/12/2026.

TODO: baixar os arquivos mensais de aposentados de jan a nov/2026 e
colocá-los em `db/raw_data/` antes de rodar `db/preparar_dados.py`.
Hoje o repositório só tem os aposentados de maio/2026
(`APOSENTADOS_052026_FULL.csv`) e os ativos de agosto/2026.

## Volume e limite do Neon Free

O arquivo de aposentados de um único mês (maio/2026) tem 398.930
linhas. Onze meses (jan a nov/2026) somam cerca de 4,4 milhões de
linhas de remuneração, sem contar ativos (1.092.160 linhas só em
ago/2026). Esse volume precisa ser validado contra o limite de
armazenamento do plano Free do Neon antes de importar tudo: se o
banco estourar o limite, importar menos meses ou subir de plano.
O esquema em 3FN reduz a repetição de texto (nomes de órgãos e
cargos passam a existir uma única vez), mas as remunerações mensais
continuam sendo uma linha por vínculo e mês.
