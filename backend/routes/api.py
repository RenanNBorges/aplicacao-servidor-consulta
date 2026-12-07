"""Busca de servidores. Filtros: nome, cargo, uf, orgao, similar e mes."""

import logging
from datetime import date

import psycopg
from flask import Blueprint, jsonify, request as req
from psycopg.rows import dict_row

from db import get_connection
from limitador import limitar_concorrencia

api = Blueprint("api", __name__, url_prefix="/api")


def normalizar_mes(valor):
    """Normaliza o filtro de mês (inválido vira None)."""
    valor = (valor or "").strip()
    if not valor:
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        pass
    try:
        ano, mes = valor.split("-")
        return date(int(ano), int(mes), 1)
    except ValueError:
        pass
    try:
        mes, ano = valor.split("/")
        return date(int(ano), int(mes), 1)
    except ValueError:
        return None


@api.route("/servidores", methods=['GET'])
@limitar_concorrencia
def search():
    """Busca servidores com filtros, paginação e total."""
    def safe_cast(param, tipo, default):
        try:
            return tipo(param)
        except:
            return default

    nome = req.args.get("nome", None)
    cargo = req.args.get("cargo", None)
    uf = req.args.get("uf", None)
    orgao = req.args.get("orgao", None)
    similar = req.args.get("similar", None)
    mes = normalizar_mes(req.args.get("mes", None))
    limite = safe_cast(req.args.get("limit"), int, 100)
    pagina = safe_cast(req.args.get("page"), int, 1)
    limite = max(1, min(limite, 100))
    pagina = max(1, pagina)

    combinacoes = []
    parametros = []

    if nome:
        combinacoes.append("nome ILIKE %s")
        parametros.append(nome if "%" in nome else f"%{nome}%")
    if cargo:
        combinacoes.append("cargo ILIKE %s")
        parametros.append(cargo if "%" in cargo else f"%{cargo}%")
    if uf:
        combinacoes.append("uf ILIKE %s")
        parametros.append(uf.upper() if "%" in uf else f"%{uf.upper()}%")
    if orgao:
        combinacoes.append("orgao ILIKE %s")
        parametros.append(orgao if "%" in orgao else f"%{orgao}%")
    if similar:
        combinacoes.append("nome ILIKE %s")
        parametros.append(similar if "%" in similar else f"%{similar}%")
    if mes:
        combinacoes.append("mes_referencia = %s")
        parametros.append(mes)

    base = "SELECT nome, cpf, cargo, uf, orgao, remuneracao FROM servidores_busca"
    if combinacoes:
        base += " WHERE " + " AND ".join(combinacoes)

    try:
        with get_connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            cur.execute("SELECT COUNT(*) AS total FROM (" + base + ") AS filtrados", parametros)
            total = cur.fetchone()["total"]
            parametros.append(limite)
            parametros.append((pagina - 1) * limite)
            cur.execute(base + " ORDER BY nome, fonte LIMIT %s OFFSET %s", parametros)
            result = cur.fetchall()
            for linha in result:
                if linha.get("remuneracao") is not None:
                    linha["remuneracao"] = float(linha["remuneracao"])
        return jsonify(total=total, data=result)

    except psycopg.Error as e:
        logging.error("Busca de servidores falhou: %s", e)
        return jsonify({"status": "error", "message": "Erro ao consultar banco!"}), 503


def _limite_opcoes(valor):
    try:
        limite = int(valor)
    except (TypeError, ValueError):
        return 50
    return max(1, min(limite, 100))


def _responder_lista(consulta, parametros):
    try:
        with get_connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            cur.execute(consulta, parametros)
            nomes = [linha["nome"] for linha in cur.fetchall()]
        return jsonify(total=len(nomes), data=nomes)
    except psycopg.Error as e:
        logging.error("Listagem falhou: %s", e)
        return jsonify({"status": "error", "message": "Erro ao consultar banco!"}), 503


@api.route("/cargos", methods=['GET'])
def listar_cargos():
    """Cargos que têm vínculo na base, para o autocomplete."""
    termo = (req.args.get("q", "") or "").strip()
    limite = _limite_opcoes(req.args.get("limit"))
    consulta = (
        "SELECT DISTINCT c.descricao AS nome FROM cargos c"
        " JOIN vinculos v ON v.cargo_id = c.id"
    )
    parametros = []
    if termo:
        consulta += " WHERE c.descricao ILIKE %s"
        parametros.append(f"%{termo}%")
    consulta += " ORDER BY c.descricao LIMIT %s"
    parametros.append(limite)
    return _responder_lista(consulta, parametros)


@api.route("/orgaos", methods=['GET'])
def listar_orgaos():
    """Órgãos que têm vínculo na base, para o autocomplete."""
    termo = (req.args.get("q", "") or "").strip()
    limite = _limite_opcoes(req.args.get("limit"))
    consulta = (
        "SELECT DISTINCT o.nome AS nome FROM orgaos o"
        " JOIN vinculos v ON v.orgao_id = o.id"
    )
    parametros = []
    if termo:
        consulta += " WHERE o.nome ILIKE %s"
        parametros.append(f"%{termo}%")
    consulta += " ORDER BY o.nome LIMIT %s"
    parametros.append(limite)
    return _responder_lista(consulta, parametros)
