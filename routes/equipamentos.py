from flask import Blueprint, jsonify, request

from auth import login_required, role_required
from banco import icone_valido
from serializadores import (SELECT_EQUIPAMENTOS, SELECT_MOVIMENTACOES, equipamento_json,
                            movimentacao_json)
from utils import (ErroAPI, banco, corpo_json, exigir_categoria, exigir_localizacao, inteiro,
                   texto)

bp = Blueprint("equipamentos", __name__, url_prefix="/api/equipamentos")

# Cada status do filtro e o que ele significa nas colunas disponivel/manutencao/inativo/transferido
FILTROS_STATUS = {
    "disponivel": "COALESCE(p.disponivel, 0) = 1 AND COALESCE(p.manutencao, 0) = 0 AND COALESCE(p.inativo, 0) = 0",
    "emuso": "COALESCE(p.disponivel, 0) = 0 AND COALESCE(p.manutencao, 0) = 0 AND COALESCE(p.inativo, 0) = 0",
    "manutencao": "COALESCE(p.disponivel, 0) = 0 AND COALESCE(p.manutencao, 0) = 1 AND COALESCE(p.inativo, 0) = 0",
    "inativo": "COALESCE(p.inativo, 0) = 1",
    "transferido": ("COALESCE(p.disponivel, 0) = 0 AND COALESCE(p.manutencao, 0) = 0 "
                    "AND COALESCE(p.inativo, 0) = 0 AND COALESCE(p.transferido, 0) = 1"),
}

# O que muda no equipamento quando o status é alterado na edição
NOVOS_VALORES_STATUS = {
    "disponivel": {"disponivel": 1, "inativo": 0, "manutencao": 0},
    "emuso": {"disponivel": 0, "inativo": 0, "manutencao": 0},
    "manutencao": {"disponivel": 0, "manutencao": 1, "inativo": 0},
    "inativo": {"disponivel": 0, "manutencao": 0, "inativo": 1},
    "transferido": {"disponivel": 0, "manutencao": 0, "inativo": 0, "transferido": 1},
}


def _buscar(con, id_periferico):
    return con.execute(
        SELECT_EQUIPAMENTOS + " AND p.id_periferico = ?", (id_periferico,)
    ).fetchone()


def _exigir_existe(con, id_periferico):
    linha = _buscar(con, id_periferico)
    if not linha:
        raise ErroAPI("Equipamento não encontrado.", 404)
    return linha


@bp.get("")
@login_required
def listar():
    """Lista equipamentos com filtros opcionais. Antiga rota /equipamentos.

    Query string: categoria (id), status, busca (marca ou nº de série),
    unidade_atual (id), setor_atual (id).
    """
    categoria = request.args.get("categoria", "todos").strip()
    status = request.args.get("status", "todos").strip().lower()
    busca = request.args.get("busca", "").strip().lower()
    unidade_atual = request.args.get("unidade_atual", "").strip()
    setor_atual = request.args.get("setor_atual", "").strip()

    if status != "todos" and status not in FILTROS_STATUS:
        raise ErroAPI("status inválido. Use: todos, disponivel, emuso, manutencao, inativo ou transferido.", 422)

    sql = SELECT_EQUIPAMENTOS
    parametros = []

    if categoria and categoria != "todos":
        if categoria.isdigit():
            sql += " AND p.categoria = ?"
            parametros.append(int(categoria))
        else:
            sql += " AND 1 = 0"  # valor estranho não pode ampliar a consulta

    if busca:
        sql += (" AND (LOWER(COALESCE(p.marca, '')) LIKE '%' || ? || '%'"
                " OR LOWER(COALESCE(p.num_serie, '')) LIKE '%' || ? || '%')")
        parametros.extend([busca, busca])

    for valor, coluna in ((unidade_atual, "p.id_unidade_atual"), (setor_atual, "p.id_setor_atual")):
        if valor:
            if valor.isdigit():
                sql += f" AND {coluna} = ?"
                parametros.append(int(valor))
            else:
                sql += " AND 1 = 0"

    if status in FILTROS_STATUS:
        sql += f" AND {FILTROS_STATUS[status]}"

    sql += " ORDER BY p.id_periferico DESC"
    with banco() as con:
        linhas = con.execute(sql, parametros).fetchall()
    return jsonify(total=len(linhas), itens=[equipamento_json(l) for l in linhas])


@bp.get("/<int:id_periferico>")
@login_required
def detalhar(id_periferico):
    with banco() as con:
        linha = _exigir_existe(con, id_periferico)
    return jsonify(equipamento=equipamento_json(linha))


@bp.post("")
@role_required("admin", "gestor")
def criar():
    """Cadastra um equipamento (nasce disponível). Antiga rota /create_item."""
    dados = corpo_json()
    id_categoria = inteiro(dados, "categoria", obrigatorio=True)
    marca = texto(dados, "marca", obrigatorio=True, minusculo=True)
    num_serie = texto(dados, "num_serie", obrigatorio=True, minusculo=True)
    id_unidade = inteiro(dados, "unidade_origem", obrigatorio=True)
    id_setor = inteiro(dados, "setor_origem", obrigatorio=True)
    icone = icone_valido(texto(dados, "icone"))  # ícone que não existe vira o padrão

    with banco() as con:
        exigir_categoria(con, id_categoria)
        exigir_localizacao(con, id_unidade, id_setor, obrigatoria=True)
        # A localização atual começa igual à origem.
        novo_id = con.execute(
            """INSERT INTO perifericos (
                   categoria, marca, num_serie, disponivel, manutencao, inativo, icone,
                   id_unidade_origem, id_setor_origem, id_unidade_atual, id_setor_atual, transferido
               ) VALUES (?, ?, ?, 1, 0, 0, ?, ?, ?, ?, ?, 0)""",
            (id_categoria, marca, num_serie, icone, id_unidade, id_setor, id_unidade, id_setor),
        ).lastrowid
        criado = _buscar(con, novo_id)
    return jsonify(equipamento=equipamento_json(criado)), 201


@bp.patch("/<int:id_periferico>")
@role_required("admin", "gestor")
def atualizar(id_periferico):
    """Edita só os campos enviados. Antiga rota /update_item.

    Campos: categoria, marca, num_serie, icone, status, unidade_origem + setor_origem (juntos).
    """
    dados = corpo_json()
    campos = {}  # coluna -> novo valor

    id_categoria = inteiro(dados, "categoria")
    marca = texto(dados, "marca")
    num_serie = texto(dados, "num_serie")
    icone = texto(dados, "icone")
    status = texto(dados, "status", minusculo=True)
    id_unidade = inteiro(dados, "unidade_origem")
    id_setor = inteiro(dados, "setor_origem")

    if status and status != "todos" and status not in NOVOS_VALORES_STATUS:
        raise ErroAPI("status inválido. Use: disponivel, emuso, manutencao, inativo ou transferido.", 422)

    if marca:
        campos["marca"] = marca
    if num_serie:
        campos["num_serie"] = num_serie
    if icone:
        campos["icone"] = icone_valido(icone)
    if status in NOVOS_VALORES_STATUS:
        campos.update(NOVOS_VALORES_STATUS[status])

    with banco() as con:
        _exigir_existe(con, id_periferico)

        if id_categoria is not None:
            exigir_categoria(con, id_categoria)
            campos["categoria"] = id_categoria
        if id_unidade is not None or id_setor is not None:
            exigir_localizacao(con, id_unidade, id_setor, obrigatoria=True)
            campos["id_unidade_origem"] = id_unidade
            campos["id_setor_origem"] = id_setor

        if not campos:
            raise ErroAPI("Nenhum campo para atualizar foi enviado.", 422)

        if status == "disponivel":
            # Voltar para "disponível" também encerra as movimentações em aberto do equipamento.
            con.execute("UPDATE emprestimos SET devolvido = 1 WHERE id_periferico = ?", (id_periferico,))

        definicoes = ", ".join(f"{coluna} = ?" for coluna in campos)
        con.execute(
            f"UPDATE perifericos SET {definicoes} WHERE id_periferico = ?",
            (*campos.values(), id_periferico),
        )
        atualizado = _buscar(con, id_periferico)
    return jsonify(equipamento=equipamento_json(atualizado))


@bp.delete("/<int:id_periferico>")
@role_required("admin", "gestor")
def excluir(id_periferico):
    """Exclusão lógica: marca como inativo e mantém o histórico. Antiga rota /deleteitem."""
    with banco() as con:
        _exigir_existe(con, id_periferico)
        con.execute(
            "UPDATE perifericos SET inativo = 1, disponivel = 0, manutencao = 0 WHERE id_periferico = ?",
            (id_periferico,),
        )
    return jsonify(mensagem="Equipamento excluído com sucesso.")


@bp.get("/<int:id_periferico>/movimentacoes")
@login_required
def movimentacoes_do_equipamento(id_periferico):
    """Histórico de um equipamento. Antiga rota /verifica_1emprestimo (que não exigia login)."""
    with banco() as con:
        _exigir_existe(con, id_periferico)
        linhas = con.execute(
            SELECT_MOVIMENTACOES + " AND e.id_periferico = ? ORDER BY e.id_emprestimo DESC",
            (id_periferico,),
        ).fetchall()
    return jsonify(total=len(linhas), itens=[movimentacao_json(l) for l in linhas])
