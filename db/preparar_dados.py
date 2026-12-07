"""Prepara e limpa os dados brutos do Portal da Transparência.

Fontes: dados.gov.br, conjuntos Gestão de Pessoas do Executivo Federal
(Aposentados e Carreiras/Cargos), arquivos mensais do Portal da
Transparência. Ver db/fontes.md para os nomes esperados dos arquivos.

Ativos ficam só com agosto/2026 (CARREIRA_082026.txt). Aposentados cobrem
janeiro a novembro/2026, um arquivo mensal APOSENTADOS_MM2026*.csv por
mês, com a coluna mes_referencia derivada do nome do arquivo.
"""

import glob
import re
from datetime import date
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
DIR_RAW = BASE_DIR / "raw_data"
DIR_CLEAN = BASE_DIR / "clean_data"

ARQUIVO_CARGOS = DIR_RAW / "CARREIRA_082026.txt"
PADRAO_APOSENTADOS = "APOSENTADOS_??2026*.csv"

TIPOS_CARGOS = {
    "Nome": "Texto", "CPF": "Texto", "Código da carreira": "Texto", "Descrição do cargo emprego": "Texto",
    "UF da UPAG de vinculação": "Texto", "Denominação do órgão de atuação": "Texto", "Mês de referência": "Texto",
    "Valor da remuneração": "Double"
}

TIPOS_APOSENTADOS = {
    "Nome": "Texto", "CPF": "Texto", "Matrícula do Servidor": "Texto", "Nome do órgão": "Texto", "Sigla do órgão": "Texto",
    "Código do órgão superior": "Texto", "Cargo": "Texto", "Classe": "Texto", "Padrão": "Texto", "Referência": "Texto",
    "Nível": "Texto", "Tipo de Aposentadoria": "Texto", "Fundamentação da inatividade": "Texto", "Nome Diploma Legal": "Texto",
    "Data publicação do Diploma Legal": "Data", "Ocorrência de ingresso no serviço público": "Texto",
    "Data de ocorrência de ingresso no serviço público": "Data", "Valor do Rendimento Líquido": "Double"
}

COLUNAS_APOSENTADOS = list(TIPOS_APOSENTADOS.keys())

MAPEAMENTO_CARGOS = {
    "Nome": "nome",
    "CPF": "cpf",
    "Código da carreira": "codigo_carreira",
    "Descrição do cargo emprego": "descricao_cargo_emprego",
    "UF da UPAG de vinculação": "uf_upag",
    "Denominação do órgão de atuação": "orgao_atuacao",
    "Mês de referência": "mes_referencia",
    "Valor da remuneração": "valor_remuneracao",
}

MAPEAMENTO_APOSENTADOS = {
    "Nome": "nome",
    "CPF": "cpf",
    "Matrícula do Servidor": "matricula_servidor",
    "Nome do órgão": "nome_orgao",
    "Sigla do órgão": "sigla_orgao",
    "Código do órgão superior": "codigo_orgao_superior",
    "Cargo": "cargo",
    "Classe": "classe",
    "Padrão": "padrao",
    "Referência": "referencia",
    "Nível": "nivel",
    "Tipo de Aposentadoria": "tipo_aposentadoria",
    "Fundamentação da inatividade": "fundamentacao_inatividade",
    "Nome Diploma Legal": "nome_diploma_legal",
    "Data publicação do Diploma Legal": "data_publicacao_diploma_legal",
    "Ocorrência de ingresso no serviço público": "ocorrencia_ingresso_servico_publico",
    "Data de ocorrência de ingresso no serviço público": "data_ingresso_servico_publico",
    "Valor do Rendimento Líquido": "valor_rendimento_liquido",
}


def limpar_textos(df):
    """Remove espaços e normaliza marcadores de ausência para NA."""
    df = df.copy()
    for coluna in df.select_dtypes(include=["object", "string"]).columns:
        df[coluna] = df[coluna].str.strip()
    df = df.replace(["", "NULL", "null", "N/A", "N/D"], pd.NA)
    return df


def ler_arquivo(caminho, skiprows=0, sem_cabecalho=False, colunas=None):
    """Lê um arquivo do Portal da Transparência em DataFrame limpo."""
    df = pd.read_csv(
        caminho, sep=";", encoding="cp1252", skiprows=skiprows, dtype="string", header=None if sem_cabecalho else "infer",
        names=colunas if sem_cabecalho else None, skipinitialspace=True, low_memory=False, on_bad_lines="skip"
    )
    df.columns = df.columns.str.strip()
    df = limpar_textos(df)
    colunas_validas = []
    for coluna in df.columns:
        if coluna and not coluna.startswith("Unnamed:"):
            colunas_validas.append(coluna)
    df = df[colunas_validas]
    df = df.dropna(axis=1, how="all")
    return df


def converter_real(serie):
    """Converte valores no formato brasileiro para número.

    Exemplo: "8.500,00" vira 8500.0. O ponto é separador de milhar e é
    removido uma única vez; a vírgula é o separador decimal.
    """
    serie = serie.str.strip()
    serie = serie.str.replace(".", "", regex=False)
    serie = serie.str.replace(",", ".", regex=False)
    return pd.to_numeric(serie, errors="coerce")


def converter_data(serie):
    """Converte datas nos formatos dd/mm/aaaa e ddmmaaaa."""
    serie = serie.str.strip()
    resultado = pd.to_datetime(serie, format="%d/%m/%Y", errors="coerce")
    faltantes = resultado.isna() & serie.notna()
    resultado.loc[faltantes] = pd.to_datetime(serie.loc[faltantes], format="%d%m%Y", errors="coerce")
    return resultado


def normalizar_mes_referencia(serie):
    """Normaliza o mês de referência para o primeiro dia do mês (DATE)."""
    serie = serie.astype("string").str.strip()
    resultado = pd.to_datetime(serie, format="%Y-%m-%d", errors="coerce")
    faltantes = resultado.isna() & serie.notna()
    resultado.loc[faltantes] = pd.to_datetime(serie.loc[faltantes], format="%m/%Y", errors="coerce")
    faltantes = resultado.isna() & serie.notna()
    resultado.loc[faltantes] = pd.to_datetime(serie.loc[faltantes], format="%Y-%m", errors="coerce")
    return resultado.dt.strftime("%Y-%m-%d")


def mes_do_arquivo_aposentados(caminho):
    """Deriva o mês de referência do nome do arquivo mensal.

    Espera APOSENTADOS_MM2026*.csv, por exemplo APOSENTADOS_052026_FULL.csv
    vira 2026-05-01. Levanta erro se o nome não seguir o padrão.
    """
    match = re.search(r"APOSENTADOS_(\d{2})(\d{4})", Path(caminho).name)
    if not match:
        raise ValueError(f"Nome de arquivo fora do padrão esperado APOSENTADOS_MM2026*.csv: {caminho}")
    mes = int(match.group(1))
    ano = int(match.group(2))
    return date(ano, mes, 1).isoformat()


def converter_tipos(df, tipos):
    """Aplica a conversão de tipos declarada para cada coluna."""
    df = df.copy()
    for coluna, tipo in tipos.items():
        if coluna not in df.columns:
            print(f"Coluna não encontrada no arquivo: {coluna}")
            continue
        if tipo == "Texto":
            df[coluna] = df[coluna].astype("string")
        elif tipo == "Numérico":
            df[coluna] = pd.to_numeric(df[coluna], errors="coerce").astype("Int64")
        elif tipo == "Double":
            df[coluna] = converter_real(df[coluna])
        elif tipo == "Data":
            df[coluna] = converter_data(df[coluna])
    return df


def remover_totais(df):
    """Remove linhas de total do arquivo, identificadas pelo nome."""
    if "Nome" not in df.columns:
        return df
    linhas_servidores = []
    for nome in df["Nome"]:
        if pd.isna(nome):
            linhas_servidores.append(False)
        elif not nome.startswith("TOTAL"):
            linhas_servidores.append(True)
        else:
            linhas_servidores.append(False)
    df = df[linhas_servidores]
    return df


def log_dataframe(nome, df):
    """Anexa ao log a contagem, os tipos e os ausentes do DataFrame."""
    DIR_CLEAN.mkdir(parents=True, exist_ok=True)
    with open(DIR_CLEAN / "log.txt", "a", encoding="utf-8") as f:
        f.write(f"\n{'=' * 50}\n")
        f.write(f"{nome}\n")
        f.write(f"{'=' * 50}\n")
        f.write(f"Quantidade de registros: {len(df)}\n")
        f.write(f"Quantidade de colunas: {len(df.columns)}\n")
        f.write("\nTipos das colunas:\n")
        f.write(f"\n{df.dtypes.to_string()}\n")
        f.write("\nValores ausentes:\n")
        f.write(f"\n{df.isna().sum().to_string()}\n")


def preparar_cargos():
    """Prepara os ativos de agosto/2026 a partir de CARREIRA_082026.txt."""
    if not ARQUIVO_CARGOS.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {ARQUIVO_CARGOS}")
    cargos = ler_arquivo(ARQUIVO_CARGOS, skiprows=1)
    cargos = remover_totais(cargos)
    cargos = converter_tipos(cargos, TIPOS_CARGOS)
    cargos = cargos.rename(columns=MAPEAMENTO_CARGOS)
    cargos["mes_referencia"] = normalizar_mes_referencia(cargos["mes_referencia"])
    log_dataframe("CARGOS", cargos)
    cargos.to_csv(DIR_CLEAN / "cargos_limpos.csv", index=False, encoding="utf-8")
    return cargos


def preparar_aposentados():
    """Prepara os aposentados de janeiro a novembro/2026.

    Lê um arquivo mensal por mês em db/raw_data/, deriva o mês de
    referência do nome do arquivo e concatena tudo em um único CSV limpo.
    """
    arquivos = sorted(glob.glob(str(DIR_RAW / PADRAO_APOSENTADOS)))
    if not arquivos:
        raise FileNotFoundError(
            "Nenhum arquivo mensal de aposentados encontrado em "
            f"{DIR_RAW}. Esperado: {PADRAO_APOSENTADOS} (jan a nov/2026)."
        )
    partes = []
    for arquivo in arquivos:
        mes = mes_do_arquivo_aposentados(arquivo)
        df = ler_arquivo(arquivo, skiprows=1, sem_cabecalho=True, colunas=COLUNAS_APOSENTADOS)
        df = remover_totais(df)
        df = converter_tipos(df, TIPOS_APOSENTADOS)
        df = df.rename(columns=MAPEAMENTO_APOSENTADOS)
        df["mes_referencia"] = mes
        log_dataframe(f"APOSENTADOS {mes}", df)
        partes.append(df)
    aposentados = pd.concat(partes, ignore_index=True)
    aposentados.to_csv(DIR_CLEAN / "aposentados_limpos.csv", index=False, encoding="utf-8")
    return aposentados


DIR_CLEAN.mkdir(parents=True, exist_ok=True)
preparar_cargos()
preparar_aposentados()

print("Arquivos salvos em clean_data/")
