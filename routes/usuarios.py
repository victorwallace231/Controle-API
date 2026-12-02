import sqlite3

from flask import Blueprint, g, jsonify
from werkzeug.security import generate_password_hash

from auth import login_required, role_required
from serializadores import (SELECT_MOVIMENTACOES, USUARIO_COLUNAS, movimentacao_json,
                            usuario_json)
from utils import ErroAPI, banco, corpo_json, exigir_email, exigir_telefone, texto

bp = Blueprint("usuarios", __name__, url_prefix="/api")

EMAIL_ADMIN_PROTEGIDO = "admin@admin.com"


def _buscar_usuario(con, id_usuario):
    return con.execute(
        f"SELECT {USUARIO_COLUNAS} FROM usuario WHERE id_usuario = ?", (id_usuario,)
    ).fetchone()


@bp.patch("/usuarios/me")
@login_required
def atualizar_meus_dados():
    """Atualiza os próprios dados (só os campos enviados). Antiga rota /updateuser."""
    dados = corpo_json()
    campos = {}  # coluna -> novo valor (os nomes das colunas vêm daqui, nunca do cliente)
    if "nome" in dados:
        campos["name_user"] = texto(dados, "nome", obrigatorio=True)
    if "email" in dados:
        campos["email_user"] = exigir_email(dados, "email")
    if "telefone" in dados:
        campos["tel_user"] = exigir_telefone(dados, "telefone", obrigatorio=True)
    if not campos:
        raise ErroAPI("Envie ao menos um campo: nome, email ou telefone.", 422)

    definicoes = ", ".join(f"{coluna} = ?" for coluna in campos)
    try:
        with banco() as con:
            con.execute(
                f"UPDATE usuario SET {definicoes} WHERE id_usuario = ?",
                (*campos.values(), g.usuario["id"]),
            )
            atualizado = _buscar_usuario(con, g.usuario["id"])
    except sqlite3.IntegrityError:
        raise ErroAPI("Já existe uma conta com esse e-mail ou telefone.", 409)
    return jsonify(usuario=usuario_json(atualizado))


@bp.delete("/usuarios/me")
@login_required
def excluir_minha_conta():
    """Exclui a própria conta. Antiga rota /deleteuser (que estava quebrada: usava a coluna user_email)."""
    try:
        with banco() as con:
            con.execute("DELETE FROM usuario WHERE id_usuario = ?", (g.usuario["id"],))
    except sqlite3.IntegrityError:
        raise ErroAPI(
            "Não é possível excluir a conta: existem movimentações registradas por este usuário.", 409
        )
    return jsonify(mensagem="Conta excluída com sucesso.")


@bp.get("/usuarios/me/movimentacoes")
@login_required
def minhas_movimentacoes():
    """Histórico de movimentações feitas por mim. Antiga rota /user_historico."""
    with banco() as con:
        linhas = con.execute(
            SELECT_MOVIMENTACOES + " AND e.id_usuario = ? ORDER BY e.id_emprestimo DESC",
            (g.usuario["id"],),
        ).fetchall()
    return jsonify(total=len(linhas), itens=[movimentacao_json(l) for l in linhas])


# ------------------------------------------------------------------ administração de usuários
@bp.post("/admin/usuarios/promover")
@role_required("admin")
def promover_admin():
    """Dá perfil admin ao usuário do e-mail informado. Antiga rota /updatetoadmin."""
    email = texto(corpo_json(), "email", obrigatorio=True, minusculo=True)
    with banco() as con:
        alterados = con.execute("UPDATE usuario SET role = 'admin' WHERE email_user = ?", (email,)).rowcount
    if not alterados:
        raise ErroAPI("Usuário não encontrado.", 404)
    return jsonify(mensagem="O usuário foi atualizado para administrador com sucesso!")


@bp.post("/admin/usuarios/remover-admin")
@role_required("admin")
def remover_admin():
    """Volta o admin para perfil 'user'. Antiga rota /removeadmin."""
    email = texto(corpo_json(), "email", obrigatorio=True, minusculo=True)
    if email == EMAIL_ADMIN_PROTEGIDO:
        raise ErroAPI("Você não pode remover essa conta de admin.", 403)
    with banco() as con:
        alterados = con.execute(
            "UPDATE usuario SET role = 'user' WHERE email_user = ? AND role = 'admin'", (email,)
        ).rowcount
    if not alterados:
        raise ErroAPI("Nenhum administrador encontrado com esse e-mail.", 404)
    return jsonify(mensagem="Os privilégios de administrador foram removidos com sucesso!")


@bp.patch("/admin/usuarios")
@role_required("admin")
def atualizar_usuario_como_admin():
    """Admin altera nome, e-mail, telefone ou senha de outro usuário. Antiga rota /update_user_adm."""
    dados = corpo_json()
    email_ref = texto(dados, "email_ref", obrigatorio=True, minusculo=True)

    campos = {}  # campos vazios ou ausentes são ignorados (igual ao comportamento antigo)
    nome = texto(dados, "nome")
    if nome:
        campos["name_user"] = nome
    novo_email = exigir_email(dados, "novo_email", obrigatorio=False)
    if novo_email:
        campos["email_user"] = novo_email
    telefone = exigir_telefone(dados, "telefone")
    if telefone:
        campos["tel_user"] = telefone
    senha = texto(dados, "senha")
    if senha:
        campos["senha_user"] = generate_password_hash(senha)
    if not campos:
        raise ErroAPI("Envie ao menos um campo para alterar: nome, novo_email, telefone ou senha.", 422)

    definicoes = ", ".join(f"{coluna} = ?" for coluna in campos)
    try:
        with banco() as con:
            usuario = con.execute(
                "SELECT id_usuario FROM usuario WHERE email_user = ?", (email_ref,)
            ).fetchone()
            if not usuario:
                raise ErroAPI("Usuário não encontrado.", 404)
            con.execute(
                f"UPDATE usuario SET {definicoes} WHERE id_usuario = ?",
                (*campos.values(), usuario["id_usuario"]),
            )
            atualizado = _buscar_usuario(con, usuario["id_usuario"])
    except sqlite3.IntegrityError:
        raise ErroAPI("Já existe uma conta com esse e-mail ou telefone.", 409)
    return jsonify(usuario=usuario_json(atualizado))
