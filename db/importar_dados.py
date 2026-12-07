"""Importa os CSVs limpos para as tabelas normalizadas (3FN).

Lê db/clean_data/cargos_limpos.csv (ativos, ago/2026) e
db/clean_data/aposentados_limpos.csv (aposentados, jan a nov/2026),
deduplica pessoas, órgãos e cargos, cria vínculos e insere uma
remuneração por vínculo e mês. A reexecução é segura: registros já
importados são reaproveitados e remunerações repetidas são ignoradas.

Conexão: usa DATABASE_URL quando definida (Neon, com sslmode=require)
e cai para DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD quando não há
DATABASE_URL. Nenhuma variável obrigatória levanta KeyError.
"""

import csv
import os
import sys
import zipfile
from datetime import date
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

COLUNAS_CARGOS = [
    "nome", "cpf", "codigo_carreira", "descricao_cargo_emprego", "uf_upag",
    "orgao_atuacao", "mes_referencia", "valor_remuneracao",
]

COLUNAS_APOSENTADOS = [
    "nome", "cpf", "matricula_servidor", "nome_orgao", "sigla_orgao",
    "codigo_orgao_superior", "cargo", "classe", "padrao", "referencia",
    "nivel", "tipo_aposentadoria", "fundamentacao_inatividade", "nome_diploma_legal",
    "data_publicacao_diploma_legal", "ocorrencia_ingresso_servico_publico",
    "data_ingresso_servico_publico", "valor_rendimento_liquido", "mes_referencia",
]


def config_conexao():
    """Monta a configuração de conexão a partir de DATABASE_URL ou das variáveis DB_*."""
    url = os.getenv("DATABASE_URL")
    if url:
        partes = urlparse(url)
        consulta = {}
        for par in partes.query.split("&"):
            if "=" in par:
                chave, valor = par.split("=", 1)
                consulta[chave] = valor
        return {
            "host": partes.hostname,
            "port": partes.port or 5432,
            "dbname": (partes.path or "").lstrip("/"),
            "user": unquote(partes.username or ""),
            "password": unquote(partes.password or ""),
            "sslmode": consulta.get("sslmode", "require"),
        }
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": os.getenv("DB_PORT", "5432"),
        "dbname": os.getenv("DB_NAME"),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
    }


def validar_config(config):
    """Garante que banco, usuário e senha foram informados antes de conectar."""
    faltando = [chave for chave in ("dbname", "user", "password") if not config.get(chave)]
    if faltando:
        raise RuntimeError(
            "Conexão incompleta: faltam " + ", ".join(faltando) +
            ". Defina DATABASE_URL ou DB_NAME, DB_USER e DB_PASSWORD."
        )


def normalizar_mes(valor):
    """Normaliza o mês de referência para o primeiro dia do mês."""
    valor = (valor or "").strip()
    if not valor:
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        pass
    try:
        mes, ano = valor.split("/")
        return date(int(ano), int(mes), 1)
    except ValueError:
        raise ValueError(f"Mês de referência inválido: {valor}")


def normalizar_data(valor):
    """Normaliza uma data no formato aaaa-mm-dd, aceitando vazio como None."""
    valor = (valor or "").strip()
    if not valor or valor.lower() in ("nat", "none", "null"):
        return None
    return date.fromisoformat(valor[:10])


def valor_ou_none(valor):
    """Converte string vazia em None, mantendo o restante como está."""
    if valor is None:
        return None
    valor = valor.strip()
    return valor if valor else None


class Importador:
    """Importa os CSVs limpos para o esquema normalizado, com caches de deduplicação."""

    def __init__(self, cursor):
        self.cursor = cursor
        self.pessoas = {}
        self.orgaos = {}
        self.cargos = {}
        self.vinculos = {}
        self.totais = {"pessoas": 0, "orgaos": 0, "cargos": 0, "vinculos": 0, "remuneracoes": 0, "aposentadorias": 0}

    def pessoa_id(self, cpf, nome):
        """Retorna o id da pessoa, criando o registro quando não existe."""
        chave = (cpf, nome)
        if chave in self.pessoas:
            return self.pessoas[chave]
        self.cursor.execute(
            "SELECT id FROM pessoas WHERE cpf = %s AND nome = %s", (cpf, nome)
        )
        linha = self.cursor.fetchone()
        if linha:
            pessoa_id = linha[0]
        else:
            self.cursor.execute(
                "INSERT INTO pessoas (cpf, nome) VALUES (%s, %s) RETURNING id", (cpf, nome)
            )
            pessoa_id = self.cursor.fetchone()[0]
            self.totais["pessoas"] += 1
        self.pessoas[chave] = pessoa_id
        return pessoa_id

    def orgao_id(self, nome, sigla, codigo_superior):
        """Retorna o id do órgão, criando o registro quando não existe."""
        if not nome:
            return None
        if nome in self.orgaos:
            return self.orgaos[nome]
        self.cursor.execute("SELECT id, sigla, codigo_orgao_superior FROM orgaos WHERE nome = %s", (nome,))
        linha = self.cursor.fetchone()
        if linha:
            orgao_id = linha[0]
            if (linha[1] is None and sigla) or (linha[2] is None and codigo_superior):
                self.cursor.execute(
                    "UPDATE orgaos SET sigla = COALESCE(sigla, %s), codigo_orgao_superior = COALESCE(codigo_orgao_superior, %s) WHERE id = %s",
                    (sigla, codigo_superior, orgao_id),
                )
        else:
            self.cursor.execute(
                "INSERT INTO orgaos (nome, sigla, codigo_orgao_superior) VALUES (%s, %s, %s) RETURNING id",
                (nome, sigla, codigo_superior),
            )
            orgao_id = self.cursor.fetchone()[0]
            self.totais["orgaos"] += 1
        self.orgaos[nome] = orgao_id
        return orgao_id

    def cargo_id(self, codigo_carreira, descricao):
        """Retorna o id do cargo, criando o registro quando não existe."""
        if not descricao:
            return None
        chave = (codigo_carreira, descricao)
        if chave in self.cargos:
            return self.cargos[chave]
        self.cursor.execute(
            "SELECT id FROM cargos WHERE descricao = %s AND (codigo_carreira = %s OR (codigo_carreira IS NULL AND %s IS NULL))",
            (descricao, codigo_carreira, codigo_carreira),
        )
        linha = self.cursor.fetchone()
        if linha:
            cargo = linha[0]
        else:
            self.cursor.execute(
                "INSERT INTO cargos (codigo_carreira, descricao) VALUES (%s, %s) RETURNING id",
                (codigo_carreira, descricao),
            )
            cargo = self.cursor.fetchone()[0]
            self.totais["cargos"] += 1
        self.cargos[chave] = cargo
        return cargo

    def vinculo_id(self, pessoa, orgao, cargo, situacao, matricula, uf, classe, padrao, referencia, nivel):
        """Retorna o id do vínculo, criando o registro quando não existe."""
        chave = (pessoa, orgao, cargo, situacao, matricula)
        if chave in self.vinculos:
            return self.vinculos[chave]
        self.cursor.execute(
            "SELECT id FROM vinculos WHERE pessoa_id = %s AND (orgao_id = %s OR (orgao_id IS NULL AND %s IS NULL)) "
            "AND (cargo_id = %s OR (cargo_id IS NULL AND %s IS NULL)) AND situacao = %s "
            "AND (matricula = %s OR (matricula IS NULL AND %s IS NULL))",
            (pessoa, orgao, orgao, cargo, cargo, situacao, matricula, matricula),
        )
        linha = self.cursor.fetchone()
        if linha:
            vinculo = linha[0]
        else:
            self.cursor.execute(
                "INSERT INTO vinculos (pessoa_id, orgao_id, cargo_id, situacao, matricula, uf, classe, padrao, referencia, nivel) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (pessoa, orgao, cargo, situacao, matricula, uf, classe, padrao, referencia, nivel),
            )
            vinculo = self.cursor.fetchone()[0]
            self.totais["vinculos"] += 1
        self.vinculos[chave] = vinculo
        return vinculo

    def remuneracao(self, vinculo, mes, valor):
        """Insere a remuneração do mês, ignorando se já existir para o vínculo."""
        if mes is None:
            return
        self.cursor.execute(
            "INSERT INTO remuneracoes (vinculo_id, mes_referencia, valor) VALUES (%s, %s, %s) "
            "ON CONFLICT (vinculo_id, mes_referencia) DO NOTHING",
            (vinculo, mes, valor),
        )
        if self.cursor.rowcount:
            self.totais["remuneracoes"] += 1

    def aposentadoria(self, vinculo, linha):
        """Insere os dados da aposentadoria do vínculo, ignorando se já existir."""
        self.cursor.execute(
            "INSERT INTO aposentadorias (vinculo_id, tipo_aposentadoria, fundamentacao_inatividade, diploma_legal, "
            "data_publicacao_diploma_legal, ocorrencia_ingresso_servico_publico, data_ingresso_servico_publico) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (vinculo_id) DO NOTHING",
            (
                vinculo,
                valor_ou_none(linha["tipo_aposentadoria"]),
                valor_ou_none(linha["fundamentacao_inatividade"]),
                valor_ou_none(linha["nome_diploma_legal"]),
                normalizar_data(linha["data_publicacao_diploma_legal"]),
                valor_ou_none(linha["ocorrencia_ingresso_servico_publico"]),
                normalizar_data(linha["data_ingresso_servico_publico"]),
            ),
        )
        if self.cursor.rowcount:
            self.totais["aposentadorias"] += 1

    def importar_cargos(self, caminho):
        """Importa os ativos de agosto/2026 para o esquema normalizado."""
        with open(caminho, mode="r", encoding="utf-8", newline="") as f:
            leitor = csv.DictReader(f)
            ausentes = set(COLUNAS_CARGOS) - set(leitor.fieldnames or [])
            if ausentes:
                raise ValueError(f"Colunas ausentes em {caminho.name}: {sorted(ausentes)}")
            for linha in leitor:
                pessoa = self.pessoa_id(linha["cpf"], linha["nome"])
                orgao = self.orgao_id(valor_ou_none(linha["orgao_atuacao"]), None, None)
                cargo = self.cargo_id(valor_ou_none(linha["codigo_carreira"]), linha["descricao_cargo_emprego"])
                vinculo = self.vinculo_id(
                    pessoa, orgao, cargo, "ativo", None,
                    valor_ou_none(linha["uf_upag"]), None, None, None, None,
                )
                self.remuneracao(vinculo, normalizar_mes(linha["mes_referencia"]), valor_ou_none(linha["valor_remuneracao"]))

    def importar_aposentados(self, caminho):
        """Importa os aposentados de jan a nov/2026 para o esquema normalizado."""
        with open(caminho, mode="r", encoding="utf-8", newline="") as f:
            leitor = csv.DictReader(f)
            ausentes = set(COLUNAS_APOSENTADOS) - set(leitor.fieldnames or [])
            if ausentes:
                raise ValueError(f"Colunas ausentes em {caminho.name}: {sorted(ausentes)}")
            for linha in leitor:
                pessoa = self.pessoa_id(linha["cpf"], linha["nome"])
                orgao = self.orgao_id(
                    valor_ou_none(linha["nome_orgao"]),
                    valor_ou_none(linha["sigla_orgao"]),
                    valor_ou_none(linha["codigo_orgao_superior"]),
                )
                cargo = self.cargo_id(None, linha["cargo"])
                vinculo = self.vinculo_id(
                    pessoa, orgao, cargo, "aposentado",
                    valor_ou_none(linha["matricula_servidor"]), None,
                    valor_ou_none(linha["classe"]), valor_ou_none(linha["padrao"]),
                    valor_ou_none(linha["referencia"]), valor_ou_none(linha["nivel"]),
                )
                self.aposentadoria(vinculo, linha)
                self.remuneracao(vinculo, normalizar_mes(linha["mes_referencia"]), valor_ou_none(linha["valor_rendimento_liquido"]))


csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

if not all(arquivo.is_file() for arquivo in (PATH_CARGOS, PATH_APOSENTADOS)) and PATH_ZIP.is_file():
    print(f"Extraindo {PATH_ZIP}...")
    with zipfile.ZipFile(PATH_ZIP, "r") as zf:
        zf.extractall(DIR_DADOS)

for arquivo in (PATH_CARGOS, PATH_APOSENTADOS):
    if not arquivo.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {arquivo}")

config = config_conexao()
validar_config(config)

with psycopg.connect(**config) as conexao:
    with conexao.cursor() as cursor:
        cursor.execute(
            "SELECT to_regclass('public.pessoas'), to_regclass('public.orgaos'), "
            "to_regclass('public.cargos'), to_regclass('public.vinculos'), "
            "to_regclass('public.remuneracoes'), to_regclass('public.aposentadorias')"
        )
        if not all(cursor.fetchone()):
            raise RuntimeError("As tabelas normalizadas não existem. Aplique db/init.sql antes de importar.")
        importador = Importador(cursor)
        importador.importar_cargos(PATH_CARGOS)
        conexao.commit()
        print(f"cargos: {importador.totais['remuneracoes']} remunerações importadas.")
        importador.importar_aposentados(PATH_APOSENTADOS)
        conexao.commit()
        print(f"aposentados: {importador.totais['aposentadorias']} aposentadorias importadas.")
        print(f"Totais: {importador.totais}")

print("Importação concluída")
