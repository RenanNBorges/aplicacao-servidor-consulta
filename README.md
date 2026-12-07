# Consulta de Pessoas - Full Stack

Aplicação Full Stack desenvolvida para consulta de servidores públicos ativos e aposentados
por nome, similaridade de nome, cargo, UF e órgão.

## Estrutura do projeto

```
aplicacao-servidor-consulta/
├── backend/
│   ├── routes/                     # armazena os endpoints
│   │   ├── health.py               # endpoint de verificação da API e conexão com o banco
│   │   └── api.py                  # endpoint de busca de servidores
│   ├── tests/                      # testes automatizados
│   ├── db.py                       # centraliza a conexão com o PostgreSQL
│   ├── limitador.py                # limita a quantidade de buscas simultâneas
│   ├── server.py                   # inicializa o servidor Flask
│   └── Dockerfile                  # imagem do backend com Gunicorn
│
├── db/
│   ├── clean_data/                 # armazena os dados limpos
│   │   └── log.txt                 # log dos dados
│   ├── fontes.md                   # fontes dos dados e arquivos mensais esperados
│   ├── importar_dados.py           # importa os dados para o banco normalizado
│   ├── preparar_dados.py           # prepara e limpa os dados
│   └── init.sql                    # SQL de inicialização e estruturação do banco (3FN)
│
├── frontend/
│   ├── lib/                        # código-fonte Dart
│   ├── pubspec.yaml
│   ├── nginx.conf                  # configuração do servidor web do frontend
│   └── Dockerfile                  # imagem do frontend (build Flutter Web + Nginx)
│
├── .env.example
├── render.yaml                     # deploy no Render (backend Docker + frontend estático)
├── docker-compose.yml
├── requirements.txt
└── README.md
```

## Modelagem do banco (3ª Forma Normal)

O esquema antigo tinha duas tabelas sem chave primária (`cargos` e
`aposentados`) com nome, órgão e cargo repetidos em texto em cada linha.
Isso violava a 3FN: atributos que dependiam de outra coisa que não a
chave da tabela. Por exemplo, `descricao_cargo_emprego` dependia de
`codigo_carreira`, `sigla_orgao` e `codigo_orgao_superior` dependiam do
órgão, e `classe`, `padrao`, `referencia` e `nivel` dependiam do cargo,
não da pessoa. Também não havia como representar o mesmo servidor em
vários meses, nem uni-lo entre ativos e aposentados.

O novo esquema (`db/init.sql`, para banco novo — ele remove as tabelas
antigas `cargos` e `aposentados`) é:

```
pessoas        (id PK, cpf, nome)                          UNIQUE(cpf, nome)
orgaos         (id PK, nome UNIQUE, sigla, codigo_orgao_superior)
cargos         (id PK, codigo_carreira, descricao)         UNIQUE(codigo_carreira, descricao)
vinculos       (id PK, pessoa_id FK, orgao_id FK, cargo_id FK,
                situacao ativo/aposentado, matricula, uf,
                classe, padrao, referencia, nivel)
remuneracoes   (id PK, vinculo_id FK, mes_referencia DATE,
                valor NUMERIC(12,2))                      UNIQUE(vinculo_id, mes_referencia)
aposentadorias (vinculo_id PK/FK, tipo_aposentadoria,
                fundamentacao_inatividade, diploma_legal,
                data_publicacao_diploma_legal,
                ocorrencia_ingresso_servico_publico,
                data_ingresso_servico_publico)
```

- Cada pessoa, órgão e cargo existe uma única vez; o vínculo liga os
  três e guarda o que é próprio do vínculo (matrícula, UF, classe,
  padrão, referência, nível e situação).
- A remuneração é uma linha por vínculo e mês, então o mesmo servidor
  pode ter jan a nov/2026 sem duplicar nome, órgão ou cargo.
- Os dados da aposentadoria ficam numa tabela própria, com o vínculo
  como chave, em vez de repetidos em cada linha de aposentado.
- O CPF do Portal da Transparência vem mascarado (`***.123.456-**`),
  por isso ele não é chave primária: pessoas diferentes podem ter o
  mesmo CPF mascarado. A identidade é o `id` serial, e a deduplicação
  usa `(cpf, nome)`.

A view `servidores_busca` foi mantida compatível com a API: devolve
`nome, cpf, cargo, uf, orgao, remuneracao, fonte` (fonte `cargos` para
ativos e `aposentados` para aposentados, como antes), com a coluna
adicional `mes_referencia` para o filtro de mês. Aposentados continuam
com `uf` NULL na view. Índices GIN com `pg_trgm` em nome, cargo e órgão,
e índices B-tree em vínculos e remunerações.

## Correção do converter_real

`db/preparar_dados.py` tinha um bug em `converter_real()`: ele removia
o ponto duas vezes, então `"8.500,00"` virava `850000` em vez de
`8500.0`. A função agora remove o ponto (separador de milhar) uma única
vez, troca a vírgula por ponto (separador decimal) e só então converte
para número. Os valores passam a ser `NUMERIC(12,2)` no banco, e não
mais inteiros sem casas decimais.

## Dados: fontes e meses cobertos

Fonte: Portal Brasileiro de Dados Abertos (dados.gov.br), conjuntos
Gestão de Pessoas do Executivo Federal — Aposentados e
Carreiras/Cargos, arquivos mensais do Portal da Transparência.
Detalhes e nomes esperados dos arquivos em `db/fontes.md`.

- Ativos: só agosto/2026 (`CARREIRA_082026.txt`, 1.092.160 linhas).
- Aposentados: janeiro a novembro/2026, um arquivo mensal
  `APOSENTADOS_MM2026*.csv` por mês. Dezembro/2026 ainda não estava
  publicado em 07/12/2026. Hoje o repositório só tem maio/2026
  (398.930 linhas); os demais meses precisam ser baixados para
  `db/raw_data/` antes de rodar o preparo.

Atenção ao volume: onze meses de aposentados somam cerca de 4,4
milhões de linhas de remuneração. Validar contra o limite de
armazenamento do plano Free do Neon antes de importar tudo.

## Execução

### 1. Configurar as variáveis de ambiente

Na raiz do projeto, copie `.env.example` para `.env` e preencha. Para
o Neon, basta `DATABASE_URL`; para o Docker local, as variáveis `DB_*`:

```dotenv
DATABASE_URL=postgresql://usuario:senha@host/neondb?sslmode=require
DB_HOST=localhost
DB_PORT=5433
DB_NAME=nome_do_banco
DB_USER=usuario
DB_PASSWORD=senha
```

### 2. Instalar as dependências

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

O backend no Docker já instala as dependências do `requirements.txt`
durante o build da imagem. A instalação local só é necessária para os
scripts executados fora do Docker: preparação e importação dos dados,
testes automatizados e execução local do backend.

### 3. Preparar os dados limpos

Antes de iniciar os serviços, gere os arquivos CSV limpos em
`db/clean_data/` a partir dos dados brutos em `db/raw_data/`:

```bash
cd db
python preparar_dados.py
cd ..
```

Esse passo gera `db/clean_data/cargos_limpos.csv` e
`db/clean_data/aposentados_limpos.csv` (usando `pandas`, instalado via
`pip install pandas` caso ainda não esteja no ambiente). O script
espera os arquivos mensais de aposentados de jan a nov/2026 em
`db/raw_data/` e falha com mensagem clara se algum mês estiver faltando.

### 4. Criar as tabelas no Neon

Aplique `db/init.sql` no banco do Neon (pela aba SQL Editor do
console ou com `psql` usando a `DATABASE_URL`). O script cria o
esquema normalizado; num banco novo não há nada a migrar.

### 5. Importar os dados

```bash
cd db
python importar_dados.py
cd ..
```

O script usa `DATABASE_URL` quando definida (com `sslmode=require`)
e cai para as variáveis `DB_*` quando não há `DATABASE_URL`. A
importação é idempotente: pessoas, órgãos, cargos e vínculos já
existentes são reaproveitados, e remunerações repetidas são ignoradas.

### 6. Iniciar os serviços locais (Docker)

```bash
docker compose up -d --build
```

O projeto utiliza PostgreSQL como banco de dados relacional. Com o
Docker Desktop em funcionamento e o arquivo `.env` configurado, esse
comando constrói as imagens, inicia o PostgreSQL (aplicando
`db/init.sql`), executa o contêiner `servidores-db-seed` para importar
automaticamente os CSVs de `db/clean_data/` (caso as tabelas ainda
estejam vazias) e, em seguida, inicia o backend e o frontend.

Verifique se os contêineres estão em execução:

```bash
docker compose ps
```

O primeiro build do frontend pode levar alguns minutos, pois o Flutter
é baixado dentro do contêiner.

### 7. Acessar a aplicação

| Serviço  | Endereço                |
| -------- | ----------------------- |
| Frontend | `http://localhost:8080` |
| API      | `http://localhost:3000` |

## Deploy no Render + Neon

`render.yaml` define dois serviços no plano free:

- Backend (web, Docker, `backend/Dockerfile`): o Gunicorn usa a porta
  injetada pelo Render (`$PORT`, com padrão 3000). A variável
  `DATABASE_URL` deve ser configurada no painel do Render, copiada do
  Neon, e nunca vai para o repositório.
- Frontend (static, Flutter Web): o build instala o Flutter, roda
  `flutter build web` com `API_BASE_URL` apontando para a URL pública
  do backend no Render, e publica `frontend/build/web`.

Depois do primeiro deploy do backend, confira a URL pública atribuída
pelo Render e ajuste `API_BASE_URL` no `render.yaml` se ela for
diferente de `https://aplicacao-servidor-consulta-backend.onrender.com`.

O health check do Render usa `GET /health` (a rota existe com e sem
barra final).

## Endpoints da API

### Health check

```
GET /health
```

Verifica se a API está em execução e se a conexão com o banco está funcionando.

Resposta de sucesso retorna status `HTTP 200 OK`:

```
{
  "status": "ok",
  "database": "connected"
}
```

Resposta de erro retorna status `HTTP 503 Service Unavailable`:

```
{
  "status": "error",
  "database": "disconnected"
}
```

### Busca de servidores

```
GET /api/servidores?page=x&<filtros>
```

Retorna servidores ativos e aposentados, com paginação. Todos os parâmetros podem ser combinados.

É recomendado sempre enviar a página e pelo menos um filtro de busca (`nome`, `cargo`, `uf`, `orgao` ou `similar`). Todos os filtros realizam busca por similaridade (`ILIKE`, insensível a maiúsculas/minúsculas e por trecho): caso o valor não contenha `%`, o backend envolve automaticamente em `%valor%`. O total é calculado com `COUNT(*)`, sem carregar todos os registros em memória.

| Parâmetro | Descrição                                                  | Exemplo                     |
| --------- | ---------------------------------------------------------- | --------------------------- |
| `nome`    | Trecho ou padrão do nome (`ILIKE`)                         | `nome=silva`                |
| `cargo`   | Trecho ou padrão do cargo (`ILIKE`)                         | `cargo=professor`           |
| `uf`      | Sigla ou trecho do estado (`ILIKE`)                         | `uf=sp`                     |
| `orgao`   | Trecho ou padrão do órgão (`ILIKE`)                         | `orgao=saude`               |
| `similar` | Padrão de nome (`ILIKE`), aceita `%` como curinga           | `similar=%25silva%25`       |
| `mes`     | Mês de referência (`aaaa-mm`, `aaaa-mm-dd` ou `mm/aaaa`)    | `mes=2026-08`               |
| `limit`   | Registros por página (padrão e máximo: 100)                 | `limit=20`                  |
| `page`    | Número da página (padrão: 1)                                | `page=2`                    |

Na URL, o `%` do parâmetro `similar` deve ser enviado como `%25`.

Valores inválidos em `limit` e `page` (como texto ou números negativos) são substituídos pelo padrão ou ajustados para o intervalo permitido.

Exemplos:

```
http://localhost:3000/api/servidores?page=5&uf=SP&limit=80
http://localhost:3000/api/servidores?page=2&similar=%25silva%25
http://localhost:3000/api/servidores?page=7&cargo=PROFESSOR&uf=RS
http://localhost:3000/api/servidores?mes=2026-05&limit=5
```

Resposta de sucesso retorna status `HTTP 200 OK`:

```
{
  "data": [
    {
      "nome": "JOAO DA SILVA",
      "cpf": "***.123.456-**",
      "cargo": "PROFESSOR",
      "uf": "SP",
      "orgao": "MINISTERIO DA EDUCACAO",
      "remuneracao": 8500.0
    }
  ],
  "total": 1532
}
```

`total` é a quantidade de registros encontrados com os filtros, considerando todas as páginas.

Erro ao consultar o banco retorna status `HTTP 503 Service Unavailable`:

```
{
  "status": "error",
  "message": "Erro ao consultar banco!"
}
```

Excesso de buscas simultâneas retorna status `HTTP 429 Too Many Requests`:

```
{
  "status": "error",
  "message": "Muitas buscas simultâneas. Tente novamente em instantes."
}
```

## Limite de buscas simultâneas

Para evitar sobrecarga do banco, o endpoint de busca limita quantas consultas podem ser executadas ao mesmo tempo. Quando todas as vagas estão ocupadas, novas buscas são recusadas imediatamente com `HTTP 429`.

O limite pode ser definido pela variável de ambiente `MAX_BUSCAS_SIMULTANEAS`, configurada no serviço `backend` do `docker-compose.yml`. Como ela não está definida, o padrão é o dobro da quantidade de núcleos do processador, adaptando o limite à máquina de execução.

O limite vale para cada worker do Gunicorn. O total de buscas simultâneas é o limite multiplicado pelo número de workers.

### Teste do limitador

Com o backend em execução, o comando abaixo envia 50 requisições simultâneas e mostra a quantidade de respostas por código HTTP:

```bash
( for i in $(seq 1 50); do curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:3000/api/servidores?similar=%25silva%25" & done; wait ) | sort | uniq -c
```

Resultado obtido com `MAX_BUSCAS_SIMULTANEAS=1` e 2 workers (2 vagas no total):

```
      2 200
     48 429
```

As 2 buscas que ocuparam as vagas foram atendidas e as demais foram recusadas, sem falhas no servidor.

## Execução com Docker e Gunicorn

O Docker Compose gerencia quatro serviços:

| Contêiner             | Função                                                              | Porta no computador |
| --------------------- | ------------------------------------------------------------------- | ------------------- |
| `servidores-db`       | Banco de dados PostgreSQL                                           | `5433`              |
| `servidores-db-seed`  | Importa automaticamente os CSVs limpos quando o banco está vazio    | —                   |
| `servidores-backend`  | API Flask executada com Gunicorn                                    | `3000`              |
| `servidores-frontend` | Frontend Flutter Web com Nginx                                      | `8080`              |

O `db-seed` aguarda o PostgreSQL estar saudável para importar os dados (se as tabelas já estiverem populadas, ele apenas encerra sem duplicar registros), e o backend aguarda o `db-seed` concluir antes de iniciar.

O backend utiliza **Gunicorn** como servidor WSGI, permitindo executar a aplicação Flask sem depender do servidor de desenvolvimento.

Sempre que o código for alterado, é necessário reconstruir as imagens com `docker compose up -d --build`.

### Acessar a API

Após iniciar os contêineres, a API estará disponível em:

```
http://localhost:3000
```

Para consultar servidores:

```
http://localhost:3000/api/servidores?uf=RS&limit=5
```

### Configuração do Gunicorn

O arquivo `backend/Dockerfile` configura o Gunicorn com:

- Endereço: `0.0.0.0:$PORT` (3000 quando `$PORT` não está definida, como no Docker local)
- Workers: `2`
- Threads por worker: `4`
- Timeout por worker: `60 segundos`
- Aplicação: `server:app`

O Gunicorn é iniciado automaticamente quando o contêiner do backend é executado.

### Consultar logs

```bash
docker compose logs backend
docker compose logs db-server
docker compose logs db-seed
docker compose logs frontend
```

### Encerrar os serviços

Na raiz do projeto, execute:

```bash
docker compose down
```

Esse comando encerra e remove os contêineres, preservando o volume de dados do PostgreSQL.

**Atenção:** não utilize `docker compose down -v` se quiser manter os dados armazenados no banco.

O `init.sql` só é executado quando o banco é criado pela primeira vez. Alterações posteriores nele não são aplicadas automaticamente a um banco existente.

## Execução local (sem Docker)

### Backend

O backend é desenvolvido em Python utilizando Flask para disponibilizar os endpoints da API. A conexão com o PostgreSQL é centralizada no módulo `db.py`, que usa `DATABASE_URL` quando definida e cai para as variáveis `DB_*` quando não há `DATABASE_URL`.

Com o banco em execução, entre na pasta `backend/` e inicie o servidor Flask:

```bash
cd backend
python server.py
```

A API estará disponível em `http://127.0.0.1:3000`. Caso o backend já esteja rodando no Docker, não é necessário iniciá-lo separadamente, pois ambos usam a porta `3000`.

### Frontend

O frontend foi desenvolvido em Flutter com suporte a Web e Desktop, utilizando Material 3 e arquitetura orientada a funcionalidades (_Feature-First_).

Na pasta `frontend/`, instale as dependências:

```bash
cd frontend
flutter pub get
```

Execute a aplicação na versão Web (Chrome):

```bash
flutter run -d chrome --dart-define=API_BASE_URL=http://127.0.0.1:3000
```

Ou na versão Desktop (Windows):

```bash
flutter run -d windows --dart-define=API_BASE_URL=http://127.0.0.1:3000
```

Caso a porta ou o IP da API sejam alterados, basta ajustar o parâmetro `--dart-define=API_BASE_URL`. Se omitido, o padrão é `http://localhost:3000`.

Para gerar os binários de produção:

```bash
flutter build web --release --dart-define=API_BASE_URL=http://127.0.0.1:3000
flutter build windows --release --dart-define=API_BASE_URL=http://127.0.0.1:3000
```

## Testes automatizados

O projeto utiliza **pytest** para executar testes unitários e de integração da API Flask.

Os testes estão organizados no diretório `backend/tests/`:

- `unit/`: verifica filtros, paginação, validação de parâmetros, proteção contra SQL Injection e tratamento de erros utilizando um banco simulado
- `integration/`: verifica consultas reais ao PostgreSQL, estrutura dos dados, filtros, paginação e requisições concorrentes
- `conftest.py`: contém as configurações compartilhadas pelos testes, incluindo o cliente de testes do Flask e a conexão simulada com o banco

### Executar os testes

Antes de executar os testes de integração, é necessário que o PostgreSQL esteja em funcionamento e contenha os dados importados.

Na raiz do projeto, instale as dependências:

```bash
pip install -r requirements.txt
```

Entre na pasta do backend:

```bash
cd backend
```

Execute todos os testes automatizados:

```bash
python -m pytest tests/ -v -p no:cacheprovider
```

Na execução realizada durante o desenvolvimento, os **21 testes passaram**, sem falhas.

### Testes de carga

Foram realizados testes de carga com requisições HTTP reais ao backend executado com Gunicorn no Docker, utilizando o script `backend/tests/integration/teste_carga_real.py`.

Os testes avaliaram três níveis de concorrência:

| Requisições | Simultâneas | Sucessos | Falhas | Tempo médio |
| ----------- | ----------- | -------- | ------ | ----------- |
| 5           | 2           | 5        | 0      | 0,37 s      |
| 10          | 5           | 10       | 0      | 0,72 s      |
| 20          | 10          | 20       | 0      | 1,27 s      |

Todas as 35 requisições foram atendidas com sucesso nas condições testadas.

Após os testes, uma nova requisição à API retornou HTTP 200, confirmando que o backend continuou respondendo normalmente.

## Tecnologias

- Python
- Flask
- Gunicorn
- Flutter
- PostgreSQL
- Docker
- Docker Compose
