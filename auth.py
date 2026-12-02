"""Autenticação por token JWT (substitui a sessão/cookie do Flask).

Fluxo: POST /api/auth/login devolve um token; o cliente manda em toda chamada
    Authorization: Bearer <token>
O token guarda só o id do usuário. O perfil (role) é lido do banco a cada
chamada, então promover/rebaixar alguém vale na hora, sem esperar o token expirar.
"""
import hashlib
import os
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, request

from utils import ErroAPI, banco

ALGORITMO = "HS256"
RESET_MINUTOS = 10


def _agora():
    return datetime.now(timezone.utc)


def _chave():
    return current_app.config["SECRET_KEY"]


def gerar_token_acesso(id_usuario, lembrar=False):
    """Devolve (token, segundos_de_validade). 'lembrar' = token longo (equivale ao 'Lembrar-me')."""
    if lembrar:
        duracao = timedelta(days=int(os.getenv("JWT_LEMBRAR_DIAS", "7")))
    else:
        duracao = timedelta(minutes=int(os.getenv("JWT_EXPIRA_MINUTOS", "480")))
    agora = _agora()
    payload = {"sub": str(id_usuario), "type": "access", "iat": agora, "exp": agora + duracao}
    return jwt.encode(payload, _chave(), algorithm=ALGORITMO), int(duracao.total_seconds())


def impressao_senha(senha_hash):
    """Resumo do hash atual da senha. Entra no token de redefinição para ele valer só uma vez."""
    return hashlib.sha256(senha_hash.encode()).hexdigest()[:16]


def gerar_token_reset(id_usuario, senha_hash):
    duracao = timedelta(minutes=RESET_MINUTOS)
    agora = _agora()
    payload = {
        "sub": str(id_usuario), "type": "reset", "pwd": impressao_senha(senha_hash),
        "iat": agora, "exp": agora + duracao,
    }
    return jwt.encode(payload, _chave(), algorithm=ALGORITMO), int(duracao.total_seconds())


def ler_token(token, tipo):
    try:
        payload = jwt.decode(
            token, _chave(), algorithms=[ALGORITMO], options={"require": ["exp", "sub", "type"]}
        )
    except jwt.ExpiredSignatureError:
        raise ErroAPI("Token expirado.", 401)
    except jwt.InvalidTokenError:
        raise ErroAPI("Token inválido.", 401)
    if payload.get("type") != tipo:
        raise ErroAPI("Token inválido para esta operação.", 401)
    return payload


def login_required(funcao):
    """Só deixa passar quem mandou um token válido. Deixa o usuário em g.usuario."""
    @wraps(funcao)
    def wrapper(*args, **kwargs):
        partes = request.headers.get("Authorization", "").split()
        if len(partes) != 2 or partes[0].lower() != "bearer":
            raise ErroAPI("Token ausente. Envie o cabeçalho Authorization: Bearer <token>.", 401)
        payload = ler_token(partes[1], "access")
        with banco() as con:
            usuario = con.execute(
                "SELECT id_usuario, name_user, email_user, tel_user, role FROM usuario WHERE id_usuario = ?",
                (payload["sub"],),
            ).fetchone()
        if not usuario:
            raise ErroAPI("O usuário deste token não existe mais.", 401)
        g.usuario = {
            "id": usuario["id_usuario"], "nome": usuario["name_user"], "email": usuario["email_user"],
            "telefone": usuario["tel_user"], "role": usuario["role"],
        }
        return funcao(*args, **kwargs)
    return wrapper


def role_required(*roles):
    """Exige login E um dos perfis informados (ex.: role_required("admin", "gestor"))."""
    def decorador(funcao):
        @wraps(funcao)
        @login_required
        def wrapper(*args, **kwargs):
            if g.usuario["role"] not in roles:
                raise ErroAPI("Acesso negado: você não tem permissão para isso.", 403)
            return funcao(*args, **kwargs)
        return wrapper
    return decorador
