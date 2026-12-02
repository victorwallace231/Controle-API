from datetime import datetime

from flask import Blueprint, g, jsonify, request

from auth import login_required, role_required
from serializadores import (SELECT_EQUIPAMENTOS, SELECT_MOVIMENTACOES, equipamento_json,
                            movimentacao_json)
from utils import (ErroAPI, banco, corpo_json, exigir_localizacao, exigir_telefone, inteiro,
                   sem_acento, texto)

bp = Blueprint("movimentacoes", __name__, url_prefix="/api/movimentacoes")

# Tipos de movimentação aceitos. A chave é o texto sem acento e em minúsculo (assim
# "Empréstimo", "emprestimo" e "EMPRÉSTIMO" valem o mesmo). O valor é:
# (nome oficial gravado no banco, disponivel, manutencao, inativo, transferido)
# = como o equipamento fica depois da movimentação.
TIPOS = {
    "transferencia de unidade": ("Transferencia de Unidade", 0, 0, 0, 1),
    "transferencia de localizacao": ("Transferência de Localização", 0, 0, 0, 1),
    "remessa para concerto": ("Remessa para Concerto", 0, 1, 0, 0),
    "retorno de concerto": ("Retorno de Concerto", 1, 0, 0, 0),
    "baixa por defeito": ("Baixa por Defeito", 0, 0, 1, 0),
    "baixa por fora de uso/obsoleto": ("Baixa por fora de uso/obsoleto", 0, 0, 1, 0),
    "emprestimo": ("Empréstimo", 0, 0, 0, 0),
    "retorno de emprestimo": ("Retorno de Empréstimo", 1, 0, 0, 0),
    "evento": ("Evento", 0, 0, 0, 0),
}


def _tipo(valor):
    achou = TIPOS.get(sem_acento(valor))
    if not achou:
        nomes = ", ".join(t[0] for t in TIPOS.values())
        raise ErroAPI(f"tipo_transfer inválido. Use um destes: {nomes}.", 422)
    return achou


@bp.get("/tipos")
@login_required
def listar_tipos():
    """Lista os tipos de movimentação aceitos (para montar um <select> no outro sistema)."""
    return jsonify(itens=[t[0] for t in TIPOS.values()])


@bp.get("")
@login_required
def listar():
    """Lista movimentações. Antiga rota /verifica_emprestimos.

    Query string: tipo (tipo_transfer), categoria (id), busca (responsável destino ou nº de série).
    """
    tipo = request.args.get("tipo", "todos").strip()
    categoria = request.args.get("categoria", "todos").strip()
    busca = request.args.get("busca", "").strip().lower()

    sql = SELECT_MOVIMENTACOES
    parametros = []

    if categoria and categoria != "todos":
        if categoria.isdigit():
            sql += " AND p.categoria = ?"
            parametros.append(int(categoria))
        else:
            sql += " AND 1 = 0"

    if tipo and sem_acento(tipo) != "todos":
        sql += " AND e.tipo_transfer = ?"
        parametros.append(_tipo(tipo)[0])

    if busca:
        # Os parênteses são importantes: sem eles o OR anulava os outros filtros.
        sql += " AND (LOWER(e.resp_dest) LIKE '%' || ? || '%' OR LOWER(p.num_serie) LIKE '%' || ? || '%')"
        parametros.extend([busca, busca])

    sql += " ORDER BY e.id_emprestimo DESC"
    with banco() as con:
        linhas = con.execute(sql, parametros).fetchall()
    return jsonify(total=len(linhas), itens=[movimentacao_json(l) for l in linhas])


@bp.get("/<int:id_emprestimo>")
@login_required
def detalhar(id_emprestimo):
    with banco() as con:
        linha = con.execute(SELECT_MOVIMENTACOES + " AND e.id_emprestimo = ?", (id_emprestimo,)).fetchone()
    if not linha:
        raise ErroAPI("Movimentação não encontrada.", 404)
    return jsonify(movimentacao=movimentacao_json(linha))


@bp.post("")
@login_required
def criar():
    """Registra uma movimentação e já atualiza o status/localização do equipamento.
    Antiga rota /create_emprestimo.

    unid_dest e setor_dest (ids) são opcionais: em branco, o equipamento mantém a localização atual.
    """
    dados = corpo_json()
    id_periferico = inteiro(dados, "id_periferico", obrigatorio=True)
    responsavel = texto(dados, "responsavel", obrigatorio=True)
    tel_responsavel = exigir_telefone(dados, "tel_responsavel")
    observacao = texto(dados, "observacao")
    responsavel_destino = texto(dados, "responsavel_destino")
    tel_responsavel_destino = exigir_telefone(dados, "tel_responsavel_destino")
    id_unidade_destino = inteiro(dados, "unid_dest")
    id_setor_destino = inteiro(dados, "setor_dest")
    rotulo, disponivel, manutencao, inativo, transferido = _tipo(
        texto(dados, "tipo_transfer", obrigatorio=True)
    )
    data_formatada = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

    with banco() as con:
        if not con.execute("SELECT 1 FROM perifericos WHERE id_periferico = ?", (id_periferico,)).fetchone():
            raise ErroAPI("Equipamento não encontrado.", 404)
        unid_dest, setor_dest = exigir_localizacao(con, id_unidade_destino, id_setor_destino)

        # COALESCE(?, coluna): se o destino veio vazio (None), a coluna continua como estava.
        con.execute(
            """UPDATE perifericos
               SET id_unidade_atual = COALESCE(?, id_unidade_atual),
                   id_setor_atual   = COALESCE(?, id_setor_atual),
                   disponivel = ?, manutencao = ?, inativo = ?, transferido = ?
               WHERE id_periferico = ?""",
            (id_unidade_destino, id_setor_destino, disponivel, manutencao, inativo, transferido, id_periferico),
        )
        id_emprestimo = con.execute(
            """INSERT INTO emprestimos
               (resp_origem, data_saida, id_periferico, tel_resp_origem, id_usuario, observacao,
                setor_dest, unid_dest, tipo_transfer, resp_dest, tel_resp_dest)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (responsavel, data_formatada, id_periferico, tel_responsavel, g.usuario["id"], observacao,
             setor_dest, unid_dest, rotulo, responsavel_destino, tel_responsavel_destino),
        ).lastrowid

        movimentacao = con.execute(
            SELECT_MOVIMENTACOES + " AND e.id_emprestimo = ?", (id_emprestimo,)
        ).fetchone()
        equipamento = con.execute(SELECT_EQUIPAMENTOS + " AND p.id_periferico = ?", (id_periferico,)).fetchone()

    return jsonify(movimentacao=movimentacao_json(movimentacao), equipamento=equipamento_json(equipamento)), 201


@bp.patch("/<int:id_emprestimo>")
@role_required("admin", "gestor")
def atualizar(id_emprestimo):
    """Corrige o responsável (destino) de uma movimentação. Antiga rota /update_emprestimo.

    A rota antiga gravava em colunas que não existem (responsavel/tel_responsavel) e dava erro;
    o formulário editava o responsável de destino, então é ele que a API altera.
    """
    dados = corpo_json()
    campos = {}
    nome = texto(dados, "responsavel_destino")
    telefone = exigir_telefone(dados, "tel_responsavel_destino")
    if nome:
        campos["resp_dest"] = nome
    if telefone:
        campos["tel_resp_dest"] = telefone
    if not campos:
        raise ErroAPI("Envie responsavel_destino e/ou tel_responsavel_destino.", 422)

    definicoes = ", ".join(f"{coluna} = ?" for coluna in campos)
    with banco() as con:
        alterados = con.execute(
            f"UPDATE emprestimos SET {definicoes} WHERE id_emprestimo = ?", (*campos.values(), id_emprestimo)
        ).rowcount
        if not alterados:
            raise ErroAPI("Movimentação não encontrada.", 404)
        linha = con.execute(SELECT_MOVIMENTACOES + " AND e.id_emprestimo = ?", (id_emprestimo,)).fetchone()
    return jsonify(movimentacao=movimentacao_json(linha))
