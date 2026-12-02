import sqlite3

from flask import Blueprint, g, jsonify
from werkzeug.security import check_password_hash, generate_password_hash

from auth import (gerar_token_acesso, gerar_token_reset, impressao_senha, ler_token,
                  login_required)
from serializadores import USUARIO_COLUNAS, usuario_json
from utils import (ErroAPI, banco, booleano, corpo_json, exigir_email, exigir_telefone,
                   limpar_telefone, texto)

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@bp.post("/register")
def register():
    """Cria uma conta (perfil 'user'). Antiga rota /cadastro."""
    dados = corpo_json()
    nome = texto(dados, "nome", obrigatorio=True)
    email = exigir_email(dados, "email")
    telefone = exigir_telefone(dados, "telefone", obrigatorio=True)
    senha = texto(dados, "senha", obrigatorio=True)
    confirmar = texto(dados, "confirmar_senha")  # opcional: só confere se vier
    if confirmar and confirmar != senha:
        raise ErroAPI("As senhas não coincidem.", 422)

    try:
        with banco() as con:
            cursor = con.execute(
                "INSERT INTO usuario (name_user, email_user, senha_user, tel_user) VALUES (?, ?, ?, ?)",
                (nome, email, generate_password_hash(senha), telefone),
            )
            novo = con.execute(
                f"SELECT {USUARIO_COLUNAS} FROM usuario WHERE id_usuario = ?", (cursor.lastrowid,)
            ).fetchone()
    except sqlite3.IntegrityError:
        raise ErroAPI("Já existe uma conta com esse e-mail ou telefone.", 409)
    return jsonify(usuario=usuario_json(novo)), 201


@bp.post("/login")
def login():
    """Confere e-mail e senha e devolve o token. Antiga rota /login."""
    dados = corpo_json()
    email = texto(dados, "email", obrigatorio=True, minusculo=True)
    senha = texto(dados, "senha", obrigatorio=True)
    lembrar = booleano(dados.get("lembrar"))

    with banco() as con:
        usuario = con.execute(
            f"SELECT {USUARIO_COLUNAS}, senha_user FROM usuario WHERE email_user = ?", (email,)
        ).fetchone()
    if not usuario or not check_password_hash(usuario["senha_user"], senha):
        raise ErroAPI("Email ou senha incorretos", 401)

    token, expira_em = gerar_token_acesso(usuario["id_usuario"], lembrar)
    return jsonify(
        access_token=token, token_type="Bearer", expires_in=expira_em, usuario=usuario_json(usuario)
    )


@bp.get("/me")
@login_required
def me():
    """Quem sou eu (útil para o outro sistema validar o token)."""
    return jsonify(usuario=g.usuario)


@bp.post("/recuperar-senha")
def recuperar_senha():
    """Passo 1: confere e-mail + telefone e devolve um token de redefinição (vale 10 min, uso único)."""
    dados = corpo_json()
    email = texto(dados, "email", obrigatorio=True, minusculo=True)
    telefone = limpar_telefone(texto(dados, "telefone", obrigatorio=True))

    with banco() as con:
        usuario = con.execute(
            "SELECT id_usuario, senha_user FROM usuario WHERE email_user = ? AND tel_user = ?",
            (email, telefone),
        ).fetchone()
    if not usuario:
        raise ErroAPI("E-mail ou telefone incorretos.", 401)

    token, expira_em = gerar_token_reset(usuario["id_usuario"], usuario["senha_user"])
    return jsonify(reset_token=token, expires_in=expira_em)


@bp.post("/redefinir-senha")
def redefinir_senha():
    """Passo 2: troca a senha usando o token do passo 1."""
    dados = corpo_json()
    token = texto(dados, "reset_token", obrigatorio=True)
    nova = texto(dados, "nova_senha", obrigatorio=True)
    confirmar = texto(dados, "confirmar_senha")
    if confirmar and confirmar != nova:
        raise ErroAPI("As senhas não coincidem.", 422)
    if len(nova) < 4:
        raise ErroAPI("A senha deve ter pelo menos 4 caracteres.", 422)

    payload = ler_token(token, "reset")
    with banco() as con:
        atual = con.execute(
            "SELECT senha_user FROM usuario WHERE id_usuario = ?", (payload["sub"],)
        ).fetchone()
        # O token só vale enquanto a senha ainda for a mesma de quando ele foi gerado.
        if not atual or impressao_senha(atual["senha_user"]) != payload.get("pwd"):
            raise ErroAPI("Token inválido ou já utilizado.", 401)
        con.execute(
            "UPDATE usuario SET senha_user = ? WHERE id_usuario = ?",
            (generate_password_hash(nova), payload["sub"]),
        )
    return jsonify(mensagem="Senha redefinida com sucesso. Entre com a nova senha.")
