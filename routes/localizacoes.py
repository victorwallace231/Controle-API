"""Unidades e setores. Só admin e gestor alteram; qualquer usuário logado consulta.

Cada setor pertence a UMA unidade (unidades diferentes podem ter setores com o mesmo nome).
A exclusão é LÓGICA (excluido = 1): o registro continua no banco, some das listas e os
equipamentos que apontavam para ele continuam ligados a ele (o histórico não se perde).
"""
import sqlite3

from flask import Blueprint, jsonify, request

from auth import login_required, role_required
from utils import ErroAPI, banco, corpo_json, inteiro, texto

bp = Blueprint("localizacoes", __name__, url_prefix="/api")

SELECT_UNIDADES = """SELECT u.id_unidade AS id, u.nome_unidade AS nome, u.excluido,
        (SELECT COUNT(*) FROM setores s
          WHERE s.id_unidade = u.id_unidade AND s.excluido = 0) AS total_setores,
        (SELECT COUNT(*) FROM perifericos p
          WHERE p.id_unidade_atual = u.id_unidade AND p.inativo = 0) AS total_equipamentos
    FROM unidades u WHERE 1=1"""

SELECT_SETORES = """SELECT s.id_setor AS id, s.nome_setor AS nome, s.id_unidade,
        u.nome_unidade AS unidade, s.excluido, u.excluido AS unidade_excluida,
        (SELECT COUNT(*) FROM perifericos p
          WHERE p.id_setor_atual = s.id_setor AND p.inativo = 0) AS total_equipamentos
    FROM setores s JOIN unidades u ON u.id_unidade = s.id_unidade WHERE 1=1"""


def _unidade_json(linha):
    return {
        "id": linha["id"], "nome": linha["nome"], "excluida": bool(linha["excluido"]),
        "total_setores": linha["total_setores"], "total_equipamentos": linha["total_equipamentos"],
    }


def _setor_json(linha):
    return {
        "id": linha["id"], "nome": linha["nome"], "id_unidade": linha["id_unidade"],
        "unidade": linha["unidade"], "excluido": bool(linha["excluido"]),
        "unidade_excluida": bool(linha["unidade_excluida"]),
        "total_equipamentos": linha["total_equipamentos"],
    }


def _quer_excluidas():
    return request.args.get("incluir_excluidas", "").strip().lower() in ("1", "true", "sim")


# ------------------------------------------------------------------ unidades
@bp.get("/unidades")
@login_required
def listar_unidades():
    """Query string opcional: incluir_excluidas=1 (usado nos filtros, que mostram também as excluídas)."""
    sql = SELECT_UNIDADES + ("" if _quer_excluidas() else " AND u.excluido = 0")
    sql += " ORDER BY u.nome_unidade COLLATE NOCASE"
    with banco() as con:
        linhas = con.execute(sql).fetchall()
    return jsonify(total=len(linhas), itens=[_unidade_json(l) for l in linhas])


@bp.post("/unidades")
@role_required("admin", "gestor")
def criar_unidade():
    nome = texto(corpo_json(), "nome", obrigatorio=True, compactar=True)
    reativada = False
    try:
        with banco() as con:
            existente = con.execute(
                "SELECT id_unidade, excluido FROM unidades WHERE nome_unidade = ?", (nome,)
            ).fetchone()
            if existente and not existente["excluido"]:
                raise ErroAPI("Já existe uma unidade com esse nome.", 409)
            if existente:
                # Já existiu e foi excluída: volta com o MESMO id (os equipamentos continuam ligados a ela)
                id_unidade = existente["id_unidade"]
                con.execute("UPDATE unidades SET excluido = 0, nome_unidade = ? WHERE id_unidade = ?",
                            (nome, id_unidade))
                reativada = True
            else:
                id_unidade = con.execute("INSERT INTO unidades (nome_unidade) VALUES (?)", (nome,)).lastrowid
            linha = con.execute(SELECT_UNIDADES + " AND u.id_unidade = ?", (id_unidade,)).fetchone()
    except sqlite3.IntegrityError:
        raise ErroAPI("Já existe uma unidade com esse nome.", 409)
    return jsonify(unidade=_unidade_json(linha), reativada=reativada), (200 if reativada else 201)


@bp.patch("/unidades/<int:id_unidade>")
@role_required("admin", "gestor")
def renomear_unidade(id_unidade):
    nome = texto(corpo_json(), "nome", obrigatorio=True, compactar=True)
    try:
        with banco() as con:
            if not con.execute(
                "SELECT 1 FROM unidades WHERE id_unidade = ? AND excluido = 0", (id_unidade,)
            ).fetchone():
                raise ErroAPI("Unidade não encontrada.", 404)
            conflito = con.execute(
                "SELECT excluido FROM unidades WHERE nome_unidade = ? AND id_unidade != ?", (nome, id_unidade)
            ).fetchone()
            if conflito:
                raise ErroAPI(
                    "Existe uma unidade excluída com esse nome. Escolha outro nome ou crie uma unidade "
                    "com esse nome para reativá-la." if conflito["excluido"]
                    else "Já existe uma unidade com esse nome.", 409)
            # Os equipamentos apontam para o ID; o nome novo aparece sozinho. O histórico de
            # movimentações continua guardando o nome da época.
            con.execute("UPDATE unidades SET nome_unidade = ? WHERE id_unidade = ?", (nome, id_unidade))
            linha = con.execute(SELECT_UNIDADES + " AND u.id_unidade = ?", (id_unidade,)).fetchone()
    except sqlite3.IntegrityError:
        raise ErroAPI("Já existe uma unidade com esse nome.", 409)
    return jsonify(unidade=_unidade_json(linha))


@bp.delete("/unidades/<int:id_unidade>")
@role_required("admin", "gestor")
def excluir_unidade(id_unidade):
    with banco() as con:
        if not con.execute(
            "SELECT 1 FROM unidades WHERE id_unidade = ? AND excluido = 0", (id_unidade,)
        ).fetchone():
            raise ErroAPI("Unidade não encontrada.", 404)
        # Os setores de uma unidade excluída também saem das listas
        setores = con.execute(
            "UPDATE setores SET excluido = 1 WHERE id_unidade = ? AND excluido = 0", (id_unidade,)
        ).rowcount
        con.execute("UPDATE unidades SET excluido = 1 WHERE id_unidade = ?", (id_unidade,))
        equipamentos = con.execute(
            "SELECT COUNT(*) FROM perifericos WHERE id_unidade_origem = ? AND inativo = 0", (id_unidade,)
        ).fetchone()[0]
    return jsonify(
        mensagem="Unidade excluída.", setores_excluidos=setores,
        equipamentos_com_essa_origem=equipamentos,
    )


# ------------------------------------------------------------------ setores
@bp.get("/setores")
@login_required
def listar_setores():
    """Query string opcional: id_unidade, incluir_excluidas=1."""
    sql = SELECT_SETORES
    parametros = []
    if not _quer_excluidas():
        sql += " AND s.excluido = 0 AND u.excluido = 0"
    id_unidade = request.args.get("id_unidade", "").strip()
    if id_unidade:
        if not id_unidade.isdigit():
            raise ErroAPI("id_unidade deve ser um número inteiro.", 422)
        sql += " AND s.id_unidade = ?"
        parametros.append(int(id_unidade))
    sql += " ORDER BY u.nome_unidade COLLATE NOCASE, s.nome_setor COLLATE NOCASE"
    with banco() as con:
        linhas = con.execute(sql, parametros).fetchall()
    return jsonify(total=len(linhas), itens=[_setor_json(l) for l in linhas])


@bp.post("/setores")
@role_required("admin", "gestor")
def criar_setor():
    dados = corpo_json()
    id_unidade = inteiro(dados, "id_unidade", obrigatorio=True)
    nome = texto(dados, "nome", obrigatorio=True, compactar=True)
    reativado = False
    try:
        with banco() as con:
            if not con.execute(
                "SELECT 1 FROM unidades WHERE id_unidade = ? AND excluido = 0", (id_unidade,)
            ).fetchone():
                raise ErroAPI("Unidade não encontrada.", 404)
            existente = con.execute(
                "SELECT id_setor, excluido FROM setores WHERE id_unidade = ? AND nome_setor = ?",
                (id_unidade, nome),
            ).fetchone()
            if existente and not existente["excluido"]:
                raise ErroAPI("Essa unidade já tem um setor com esse nome.", 409)
            if existente:
                # Já existiu nesta unidade e foi excluído: volta com o MESMO id
                id_setor = existente["id_setor"]
                con.execute("UPDATE setores SET excluido = 0, nome_setor = ? WHERE id_setor = ?",
                            (nome, id_setor))
                reativado = True
            else:
                id_setor = con.execute(
                    "INSERT INTO setores (nome_setor, id_unidade) VALUES (?, ?)", (nome, id_unidade)
                ).lastrowid
            linha = con.execute(SELECT_SETORES + " AND s.id_setor = ?", (id_setor,)).fetchone()
    except sqlite3.IntegrityError:
        raise ErroAPI("Essa unidade já tem um setor com esse nome.", 409)
    return jsonify(setor=_setor_json(linha), reativado=reativado), (200 if reativado else 201)


@bp.patch("/setores/<int:id_setor>")
@role_required("admin", "gestor")
def atualizar_setor(id_setor):
    """Renomeia o setor e/ou muda de unidade (envie nome e/ou id_unidade)."""
    dados = corpo_json()
    novo_nome = texto(dados, "nome", compactar=True)
    novo_id_unidade = inteiro(dados, "id_unidade")
    if not novo_nome and novo_id_unidade is None:
        raise ErroAPI("Envie o novo nome e/ou a nova unidade (id_unidade).", 422)

    try:
        with banco() as con:
            antigo = con.execute(
                """SELECT s.nome_setor, s.id_unidade FROM setores s
                   WHERE s.id_setor = ? AND s.excluido = 0""", (id_setor,)
            ).fetchone()
            if not antigo:
                raise ErroAPI("Setor não encontrado.", 404)

            nome = novo_nome or antigo["nome_setor"]
            id_unidade_destino = antigo["id_unidade"] if novo_id_unidade is None else novo_id_unidade
            mudou_unidade = id_unidade_destino != antigo["id_unidade"]
            if mudou_unidade and not con.execute(
                "SELECT 1 FROM unidades WHERE id_unidade = ? AND excluido = 0", (id_unidade_destino,)
            ).fetchone():
                raise ErroAPI("Unidade não encontrada.", 404)

            conflito = con.execute(
                "SELECT excluido FROM setores WHERE id_unidade = ? AND nome_setor = ? AND id_setor != ?",
                (id_unidade_destino, nome, id_setor),
            ).fetchone()
            if conflito:
                raise ErroAPI(
                    "Existe um setor excluído com esse nome na unidade escolhida. Escolha outro nome ou "
                    "crie um setor com esse nome para reativá-lo." if conflito["excluido"]
                    else "A unidade escolhida já tem um setor com esse nome.", 409)

            con.execute("UPDATE setores SET nome_setor = ?, id_unidade = ? WHERE id_setor = ?",
                        (nome, id_unidade_destino, id_setor))
            acompanharam_origem = acompanharam_atual = 0
            if mudou_unidade:
                # A origem do equipamento é o setor: quem era deste setor passa para a nova unidade.
                acompanharam_origem = con.execute(
                    "UPDATE perifericos SET id_unidade_origem = ? WHERE id_setor_origem = ?",
                    (id_unidade_destino, id_setor)).rowcount
                acompanharam_atual = con.execute(
                    "UPDATE perifericos SET id_unidade_atual = ? WHERE id_setor_atual = ?",
                    (id_unidade_destino, id_setor)).rowcount
            linha = con.execute(SELECT_SETORES + " AND s.id_setor = ?", (id_setor,)).fetchone()
    except sqlite3.IntegrityError:
        raise ErroAPI("A unidade escolhida já tem um setor com esse nome.", 409)
    return jsonify(
        setor=_setor_json(linha),
        equipamentos_origem_atualizados=acompanharam_origem,
        equipamentos_atuais_atualizados=acompanharam_atual,
    )


@bp.delete("/setores/<int:id_setor>")
@role_required("admin", "gestor")
def excluir_setor(id_setor):
    with banco() as con:
        if not con.execute(
            "SELECT 1 FROM setores WHERE id_setor = ? AND excluido = 0", (id_setor,)
        ).fetchone():
            raise ErroAPI("Setor não encontrado.", 404)
        con.execute("UPDATE setores SET excluido = 1 WHERE id_setor = ?", (id_setor,))
        equipamentos = con.execute(
            "SELECT COUNT(*) FROM perifericos WHERE id_setor_origem = ? AND inativo = 0", (id_setor,)
        ).fetchone()[0]
    return jsonify(mensagem="Setor excluído.", equipamentos_com_essa_origem=equipamentos)
