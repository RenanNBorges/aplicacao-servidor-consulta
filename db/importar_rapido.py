"""Importacao rapida para o Neon.

Carrega os CSVs limpos com COPY para tabelas temporarias e depois
normaliza tudo com INSERT SELECT dentro do banco. Bem mais rapido
que inserir linha por linha, que levaria horas com 1,5 milhao de linhas.

Ativos: ago/2026, limitado a 300 mil linhas porque o Neon Free tem
limite de 1 GB e o arquivo completo nao cabe. Aposentados: mai/2026,
mes fixo 2026-05-01 porque o arquivo limpo nao tem coluna de mes.
"""

import os
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

import psycopg
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DIR_DADOS = BASE_DIR / "clean_data"
PATH_CARGOS = DIR_DADOS / "cargos_limpos.csv"
PATH_APOSENTADOS = DIR_DADOS / "aposentados_limpos.csv"
PATH_ZIP = DIR_DADOS / "dados.zip"

load_dotenv(BASE_DIR.parent / ".env")


def config_conexao():
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL nao definida")
    partes = urlparse(url)
    consulta = dict(par.split("=", 1) for par in partes.query.split("&") if "=" in par)
    return {
        "host": partes.hostname,
        "port": partes.port or 5432,
        "dbname": (partes.path or "").lstrip("/"),
        "user": unquote(partes.username or ""),
        "password": unquote(partes.password or ""),
        "sslmode": consulta.get("sslmode", "require"),
    }


SQL = """
DROP TABLE IF EXISTS cargos_stage;
DROP TABLE IF EXISTS aposentados_stage;
CREATE TEMP TABLE cargos_stage (
    nome TEXT, cpf TEXT, codigo_carreira TEXT, descricao_cargo_emprego TEXT,
    uf_upag TEXT, orgao_atuacao TEXT, mes_referencia TEXT, valor_remuneracao TEXT
);
CREATE TEMP TABLE aposentados_stage (
    nome TEXT, cpf TEXT, matricula_servidor TEXT, nome_orgao TEXT, sigla_orgao TEXT,
    codigo_orgao_superior TEXT, cargo TEXT, classe TEXT, padrao TEXT, referencia TEXT,
    nivel TEXT, tipo_aposentadoria TEXT, fundamentacao_inatividade TEXT,
    nome_diploma_legal TEXT, data_publicacao_diploma_legal TEXT,
    ocorrencia_ingresso_servico_publico TEXT, data_ingresso_servico_publico TEXT,
    valor_rendimento_liquido TEXT
);
"""

NORMALIZAR = """
INSERT INTO pessoas (cpf, nome)
SELECT DISTINCT cpf, nome FROM cargos_stage
ON CONFLICT DO NOTHING;
INSERT INTO pessoas (cpf, nome)
SELECT DISTINCT cpf, nome FROM aposentados_stage
ON CONFLICT DO NOTHING;
INSERT INTO orgaos (nome, sigla, codigo_orgao_superior)
SELECT DISTINCT orgao_atuacao, NULL, NULL FROM cargos_stage WHERE orgao_atuacao IS NOT NULL AND orgao_atuacao <> ''
ON CONFLICT (nome) DO NOTHING;
INSERT INTO orgaos (nome, sigla, codigo_orgao_superior)
SELECT DISTINCT nome_orgao, NULLIF(sigla_orgao, ''), NULLIF(codigo_orgao_superior, '') FROM aposentados_stage WHERE nome_orgao IS NOT NULL AND nome_orgao <> ''
ON CONFLICT (nome) DO NOTHING;
INSERT INTO cargos (codigo_carreira, descricao)
SELECT DISTINCT codigo_carreira, descricao_cargo_emprego FROM cargos_stage
ON CONFLICT DO NOTHING;
INSERT INTO cargos (codigo_carreira, descricao)
SELECT DISTINCT NULL, cargo FROM aposentados_stage WHERE cargo IS NOT NULL AND cargo <> ''
ON CONFLICT DO NOTHING;
INSERT INTO vinculos (pessoa_id, orgao_id, cargo_id, situacao, matricula, uf, classe, padrao, referencia, nivel)
SELECT DISTINCT p.id, o.id, c.id, 'ativo', NULL, NULLIF(s.uf_upag, ''), NULL, NULL, NULL, NULL
FROM cargos_stage s
JOIN pessoas p ON p.cpf = s.cpf AND p.nome = s.nome
LEFT JOIN orgaos o ON o.nome = s.orgao_atuacao
LEFT JOIN cargos c ON c.descricao = s.descricao_cargo_emprego AND (c.codigo_carreira = s.codigo_carreira OR (c.codigo_carreira IS NULL AND s.codigo_carreira IS NULL))
ON CONFLICT DO NOTHING;
INSERT INTO vinculos (pessoa_id, orgao_id, cargo_id, situacao, matricula, uf, classe, padrao, referencia, nivel)
SELECT DISTINCT p.id, o.id, c.id, 'aposentado', NULLIF(s.matricula_servidor, ''), NULL, NULLIF(s.classe, ''), NULLIF(s.padrao, ''), NULLIF(s.referencia, ''), NULLIF(s.nivel, '')
FROM aposentados_stage s
JOIN pessoas p ON p.cpf = s.cpf AND p.nome = s.nome
LEFT JOIN orgaos o ON o.nome = s.nome_orgao
LEFT JOIN cargos c ON c.descricao = s.cargo
ON CONFLICT DO NOTHING;
INSERT INTO remuneracoes (vinculo_id, mes_referencia, valor)
SELECT v.id, DATE '2026-08-01', (NULLIF(s.valor_remuneracao, '')::numeric / 100)
FROM cargos_stage s
JOIN pessoas p ON p.cpf = s.cpf AND p.nome = s.nome
JOIN vinculos v ON v.pessoa_id = p.id AND v.situacao = 'ativo'
ON CONFLICT (vinculo_id, mes_referencia) DO NOTHING;
INSERT INTO remuneracoes (vinculo_id, mes_referencia, valor)
SELECT v.id, DATE '2026-05-01', (NULLIF(s.valor_rendimento_liquido, '')::numeric / 100)
FROM aposentados_stage s
JOIN pessoas p ON p.cpf = s.cpf AND p.nome = s.nome
JOIN vinculos v ON v.pessoa_id = p.id AND v.situacao = 'aposentado' AND (v.matricula = NULLIF(s.matricula_servidor, '') OR (v.matricula IS NULL AND NULLIF(s.matricula_servidor, '') IS NULL))
ON CONFLICT (vinculo_id, mes_referencia) DO NOTHING;
INSERT INTO aposentadorias (vinculo_id, tipo_aposentadoria, fundamentacao_inatividade, diploma_legal, data_publicacao_diploma_legal, ocorrencia_ingresso_servico_publico, data_ingresso_servico_publico)
SELECT DISTINCT v.id, NULLIF(s.tipo_aposentadoria, ''), NULLIF(s.fundamentacao_inatividade, ''), NULLIF(s.nome_diploma_legal, ''), (CASE WHEN NULLIF(s.data_publicacao_diploma_legal, '') ~ '^[0-9]{8}$' THEN to_date(lpad(NULLIF(s.data_publicacao_diploma_legal, ''), 8, '0'), 'DDMMYYYY') ELSE NULLIF(s.data_publicacao_diploma_legal, '')::date END), NULLIF(s.ocorrencia_ingresso_servico_publico, ''), (CASE WHEN NULLIF(s.data_ingresso_servico_publico, '') ~ '^[0-9]{8}$' THEN to_date(lpad(NULLIF(s.data_ingresso_servico_publico, ''), 8, '0'), 'DDMMYYYY') ELSE NULLIF(s.data_ingresso_servico_publico, '')::date END)
FROM aposentados_stage s
JOIN pessoas p ON p.cpf = s.cpf AND p.nome = s.nome
JOIN vinculos v ON v.pessoa_id = p.id AND v.situacao = 'aposentado' AND (v.matricula = NULLIF(s.matricula_servidor, '') OR (v.matricula IS NULL AND NULLIF(s.matricula_servidor, '') IS NULL))
ON CONFLICT (vinculo_id) DO NOTHING;
"""

CONTAGENS = """
SELECT 'pessoas', COUNT(*) FROM pessoas
UNION ALL SELECT 'orgaos', COUNT(*) FROM orgaos
UNION ALL SELECT 'cargos', COUNT(*) FROM cargos
UNION ALL SELECT 'vinculos', COUNT(*) FROM vinculos
UNION ALL SELECT 'remuneracoes', COUNT(*) FROM remuneracoes
UNION ALL SELECT 'aposentadorias', COUNT(*) FROM aposentadorias;
"""


def main():
    if not all(p.is_file() for p in (PATH_CARGOS, PATH_APOSENTADOS)) and PATH_ZIP.is_file():
        print(f"Extraindo {PATH_ZIP}...")
        with zipfile.ZipFile(PATH_ZIP, "r") as zf:
            zf.extractall(DIR_DADOS)
    for arquivo in (PATH_CARGOS, PATH_APOSENTADOS):
        if not arquivo.is_file():
            raise FileNotFoundError(f"Arquivo nao encontrado: {arquivo}")
    config = config_conexao()
    with psycopg.connect(**config, autocommit=True) as conexao:
        with conexao.cursor() as cursor:
            cursor.execute(SQL)
            with open(PATH_CARGOS, encoding="utf-8") as f:
                next(f)
                with cursor.copy("COPY cargos_stage FROM STDIN WITH (FORMAT csv, HEADER false)") as copia:
                    for i, linha in enumerate(f):
                        if i >= 300000:
                            break
                        copia.write(linha)
            print("cargos_stage carregado (limite 300000 linhas)")
            with open(PATH_APOSENTADOS, encoding="utf-8") as f:
                next(f)
                with cursor.copy("COPY aposentados_stage FROM STDIN WITH (FORMAT csv, HEADER false)") as copia:
                    for linha in f:
                        copia.write(linha)
            print("aposentados_stage carregado")
            cursor.execute(NORMALIZAR)
            cursor.execute(CONTAGENS)
            for nome, total in cursor.fetchall():
                print(f"{nome}: {total}")
    print("Importacao concluida")


if __name__ == "__main__":
    sys.exit(main())
