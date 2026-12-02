import re
import sqlite3

from flask import Blueprint, jsonify

from auth import login_required, role_required
from utils import ErroAPI, banco, corpo_json, texto

bp = Blueprint("icones", __name__, url_prefix="/api/icones")


@bp.get("")
@login_required
def listar():
    with banco() as con:
        linhas = con.execute("SELECT classe, nome FROM icones ORDER BY id_icone").fetchall()
    return jsonify(total=len(linhas), itens=[{"classe": l["classe"], "nome": l["nome"]} for l in linhas])


@bp.post("")
@role_required("admin", "gestor")
def criar():
    """Adiciona um ícone do Bootstrap Icons. Antiga rota /create_icone."""
    dados = corpo_json()
    classe = texto(dados, "classe", minusculo=True)
    nome = texto(dados, "nome")

    # Aceita "mouse", "bi-mouse" ou "bi bi-mouse"
    classe = classe.replace("bi bi-", "bi-")
    if classe and not classe.startswith("bi-"):
        classe = "bi-" + classe

    if not re.fullmatch(r"bi-[a-z0-9]+(-[a-z0-9]+)*", classe) or len(classe) > 60:
        raise ErroAPI("Nome de ícone inválido. Use algo como bi-mouse2.", 400)
    if not nome:
        nome = classe[3:].replace("-", " ").capitalize()
    nome = nome[:40]

    try:
        with banco() as con:
            con.execute("INSERT INTO icones (classe, nome) VALUES (?, ?)", (classe, nome))
    except sqlite3.IntegrityError:
        raise ErroAPI("Esse ícone já está na lista.", 409)
    return jsonify(icone={"classe": classe, "nome": nome}), 201
