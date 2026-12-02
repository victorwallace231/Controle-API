"""Funções de apoio usadas por todas as rotas da API."""
import re
import unicodedata
from contextlib import contextmanager

from flask import request

from banco import conectar_banco, resolver_localizacao

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ErroAPI(Exception):
    """Erro "esperado" (dado inválido, sem permissão, não encontrado...).

    O app.py transforma em JSON: {"erro": "<mensagem>"} com o status HTTP escolhido.
    """

    def __init__(self, mensagem, status=400):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status = status


@contextmanager
def banco():
    """Abre o banco, confirma (commit) se tudo deu certo e desfaz (rollback) se der erro.

    Uso:  with banco() as con:
              con.execute(...)
    """
    conexao = conectar_banco()
    try:
        yield conexao
        conexao.commit()
    except BaseException:
        conexao.rollback()
        raise
    finally:
        conexao.close()


# ------------------------------------------------------------------ leitura do corpo JSON
def corpo_json():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        raise ErroAPI("Envie um corpo JSON válido (Content-Type: application/json).", 400)
    return dados


def texto(dados, campo, obrigatorio=False, minusculo=False, compactar=False):
    """Lê um campo de texto do JSON, sem espaços sobrando. Números viram texto."""
    valor = dados.get(campo)
    if valor is None:
        valor = ""
    if isinstance(valor, bool) or not isinstance(valor, (str, int)):
        raise ErroAPI(f"O campo '{campo}' deve ser um texto.", 422)
    valor = str(valor).strip()
    if compactar:  # tira também os espaços repetidos no meio
        valor = " ".join(valor.split())
    if minusculo:
        valor = valor.lower()
    if obrigatorio and not valor:
        raise ErroAPI(f"O campo '{campo}' é obrigatório.", 422)
    return valor


def inteiro(dados, campo, obrigatorio=False):
    """Lê um campo inteiro (aceita 3 ou "3"). Devolve None se estiver vazio e não for obrigatório."""
    valor = dados.get(campo)
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        if obrigatorio:
            raise ErroAPI(f"O campo '{campo}' é obrigatório.", 422)
        return None
    if isinstance(valor, bool):
        raise ErroAPI(f"O campo '{campo}' deve ser um número inteiro.", 422)
    if isinstance(valor, int):
        return valor
    if isinstance(valor, str) and valor.strip().isdigit():
        return int(valor.strip())
    raise ErroAPI(f"O campo '{campo}' deve ser um número inteiro.", 422)


def booleano(valor):
    if isinstance(valor, str):
        return valor.strip().lower() in ("1", "true", "sim", "yes", "on")
    return bool(valor)


def limpar_telefone(valor):
    """Deixa só os dígitos (tira espaços, parênteses, traços...)."""
    return re.sub(r"\D", "", str(valor or ""))


def exigir_telefone(dados, campo, obrigatorio=False):
    bruto = texto(dados, campo, obrigatorio=obrigatorio)
    if not bruto:
        return ""
    numero = limpar_telefone(bruto)
    if not (10 <= len(numero) <= 11):
        raise ErroAPI("Telefone inválido. Informe DDD + número (10 ou 11 dígitos).", 422)
    return numero


def exigir_email(dados, campo, obrigatorio=True):
    email = texto(dados, campo, obrigatorio=obrigatorio, minusculo=True)
    if email and not EMAIL_REGEX.match(email):
        raise ErroAPI("E-mail inválido.", 422)
    return email


def sem_acento(valor):
    """Minúsculo e sem acento, para comparar textos ("Empréstimo" == "emprestimo")."""
    base = unicodedata.normalize("NFKD", str(valor or ""))
    return "".join(c for c in base if not unicodedata.combining(c)).lower().strip()


# ------------------------------------------------------------------ regras compartilhadas
def exigir_categoria(cursor, id_categoria):
    achou = cursor.execute(
        "SELECT 1 FROM categorias WHERE id_categoria = ? AND COALESCE(excluido, 0) = 0", (id_categoria,)
    ).fetchone()
    if not achou:
        raise ErroAPI("Categoria inválida ou excluída.", 422)


def exigir_localizacao(cursor, id_unidade, id_setor, obrigatoria=False):
    """Confere se o setor existe, não foi excluído e pertence à unidade.

    Devolve (nome_unidade, nome_setor), ou ("", "") quando os dois vieram vazios
    e a localização não é obrigatória.
    """
    if id_unidade is None and id_setor is None and not obrigatoria:
        return ("", "")
    if id_unidade is None or id_setor is None:
        raise ErroAPI("Informe a unidade e o setor juntos.", 422)
    local = resolver_localizacao(cursor, str(id_unidade), str(id_setor))
    if not local or not local[0]:
        raise ErroAPI("Unidade ou setor inválido. Escolha um setor que pertença à unidade selecionada.", 422)
    return local

