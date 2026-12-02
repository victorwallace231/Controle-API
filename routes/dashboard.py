from flask import Blueprint, jsonify, request

from auth import login_required
from serializadores import SELECT_MOVIMENTACOES, movimentacao_json
from utils import ErroAPI, banco

bp = Blueprint("dashboard", __name__, url_prefix="/api")


@bp.get("/dashboard")
@login_required
def dashboard():
    """Totais por status + movimentações (mais recentes primeiro). Antiga rota /dashboard.

    Query string opcional: limite (quantas movimentações devolver; padrão = todas).
    """
    limite = request.args.get("limite", "").strip()
    if limite and not limite.isdigit():
        raise ErroAPI("limite deve ser um número inteiro.", 422)

    sql = SELECT_MOVIMENTACOES + " ORDER BY e.id_emprestimo DESC"
    parametros = []
    if limite:
        sql += " LIMIT ?"
        parametros.append(int(limite))

    with banco() as con:
        totais = con.execute(
            """SELECT
                   COUNT(*) AS total,
                   COALESCE(SUM(CASE WHEN disponivel = 1 THEN 1 ELSE 0 END), 0) AS disponiveis,
                   COALESCE(SUM(CASE WHEN disponivel = 0 AND manutencao = 0 AND inativo = 0 THEN 1 ELSE 0 END), 0) AS em_uso,
                   COALESCE(SUM(CASE WHEN disponivel = 0 AND manutencao = 1 AND inativo = 0 THEN 1 ELSE 0 END), 0) AS manutencao
               FROM perifericos"""
        ).fetchone()
        movimentacoes = con.execute(sql, parametros).fetchall()

    return jsonify(
        resumo={
            "total": totais["total"], "disponiveis": totais["disponiveis"],
            "em_uso": totais["em_uso"], "manutencao": totais["manutencao"],
        },
        movimentacoes=[movimentacao_json(l) for l in movimentacoes],
    )
