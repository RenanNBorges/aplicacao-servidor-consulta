"""Centraliza a conexão com o PostgreSQL.

Usa DATABASE_URL quando definida (Neon, com sslmode=require) e cai para
DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD quando não há DATABASE_URL.
"""

import os
from pathlib import Path
from urllib.parse import unquote, urlparse

import psycopg
from dotenv import load_dotenv

env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(env_path)


def get_connection():
    """Abre uma conexão com o PostgreSQL a partir de DATABASE_URL ou das variáveis DB_*."""
    url = os.getenv("DATABASE_URL")
    if url:
        partes = urlparse(url)
        consulta = {}
        for par in partes.query.split("&"):
            if "=" in par:
                chave, valor = par.split("=", 1)
                consulta[chave] = valor
        return psycopg.connect(
            host=partes.hostname,
            port=partes.port or 5432,
            dbname=(partes.path or "").lstrip("/"),
            user=unquote(partes.username or ""),
            password=unquote(partes.password or ""),
            sslmode=consulta.get("sslmode", "require"),
            connect_timeout=5,
        )
    return psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        connect_timeout=5,
    )
