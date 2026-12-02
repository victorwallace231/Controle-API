from flask import Blueprint, jsonify

from auth import login_required, role_required
from utils import ErroAPI, banco, corpo_json, texto

bp = Blueprint("categorias", __name__, url_prefix="/api/categorias")

# A categoria 1 ("sem categoria") é a padrão do sistema: não pode ser alterada nem excluída.
CATEGORIA_PADRAO = 1


def _json(linha):
    return {"id": linha["id_categoria"], "nome": linha["categoria"]}


def _buscar_ativa(con, id_categoria):
    linha = con.execute(
        "SELECT id_categoria, categoria FROM categorias WHERE id_categoria = ? AND COALESCE(excluido, 0) = 0",
        (id_categoria,),
    ).fetchone()
    if not linha:
        raise ErroAPI("Categoria não encontrada.", 404)
    return linha


@bp.get("")
@login_required
def listar():
    with banco() as con:
        linhas = con.execute(
            """SELECT id_categoria, categoria FROM categorias
               WHERE COALESCE(excluido, 0) = 0 ORDER BY categoria COLLATE NOCASE"""
        ).fetchall()
    return jsonify(total=len(linhas), itens=[_json(l) for l in linhas])


@bp.post("")
@role_required("admin", "gestor")
def criar():
    nome = texto(corpo_json(), "nome", obrigatorio=True, minusculo=True)
    with banco() as con:
        novo_id = con.execute("INSERT INTO categorias (categoria) VALUES (?)", (nome,)).lastrowid
        linha = con.execute(
            "SELECT id_categoria, categoria FROM categorias WHERE id_categoria = ?", (novo_id,)
        ).fetchone()
    return jsonify(categoria=_json(linha)), 201


@bp.patch("/<int:id_categoria>")
@role_required("admin", "gestor")
def renomear(id_categoria):
    if id_categoria == CATEGORIA_PADRAO:
        raise ErroAPI("Você não pode alterar essa categoria.", 403)
    nome = texto(corpo_json(), "nome", obrigatorio=True, minusculo=True)
    with banco() as con:
        _buscar_ativa(con, id_categoria)
        con.execute("UPDATE categorias SET categoria = ? WHERE id_categoria = ?", (nome, id_categoria))
        linha = _buscar_ativa(con, id_categoria)
    return jsonify(categoria=_json(linha))


@bp.delete("/<int:id_categoria>")
@role_required("admin", "gestor")
def excluir(id_categoria):
    """Exclusão lógica. Os equipamentos da categoria passam para 'sem categoria' (id 1)."""
    if id_categoria == CATEGORIA_PADRAO:
        raise ErroAPI("Você não pode excluir essa categoria.", 403)
    with banco() as con:
        _buscar_ativa(con, id_categoria)
        con.execute("UPDATE categorias SET excluido = 1 WHERE id_categoria = ?", (id_categoria,))
        movidos = con.execute(
            "UPDATE perifericos SET categoria = ? WHERE categoria = ?", (CATEGORIA_PADRAO, id_categoria)
        ).rowcount
    return jsonify(
        mensagem='Categoria excluída. Os equipamentos dela foram movidos para "sem categoria".',
        equipamentos_movidos=movidos,
    )
