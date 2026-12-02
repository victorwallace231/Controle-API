"""Consultas SQL de leitura e a conversão das linhas do banco para JSON.

As rotas devolvem sempre dicionários com nomes claros (nada de índice numérico
como nos templates antigos).
"""
from datetime import datetime

USUARIO_COLUNAS = "id_usuario, name_user, email_user, tel_user, role"


def usuario_json(linha):
    return {
        "id": linha["id_usuario"],
        "nome": linha["name_user"],
        "email": linha["email_user"],
        "telefone": linha["tel_user"],
        "role": linha["role"],
    }


# ------------------------------------------------------------------ equipamentos
SELECT_EQUIPAMENTOS = """SELECT
        p.id_periferico AS id, p.categoria AS categoria_id, c.categoria AS categoria_nome,
        p.marca, p.num_serie, p.icone,
        p.disponivel, p.manutencao, p.inativo, p.transferido,
        p.id_unidade_origem, uo.nome_unidade AS unidade_origem,
        p.id_setor_origem,   so.nome_setor   AS setor_origem,
        p.id_unidade_atual,  ua.nome_unidade AS unidade_atual,
        p.id_setor_atual,    sa.nome_setor   AS setor_atual
    FROM perifericos p
    JOIN categorias c ON p.categoria = c.id_categoria
    LEFT JOIN unidades uo ON uo.id_unidade = p.id_unidade_origem
    LEFT JOIN setores  so ON so.id_setor   = p.id_setor_origem
    LEFT JOIN unidades ua ON ua.id_unidade = p.id_unidade_atual
    LEFT JOIN setores  sa ON sa.id_setor   = p.id_setor_atual
    WHERE 1=1"""


def _status(linha):
    if linha["inativo"]:
        return "inativo"
    if linha["disponivel"]:
        return "disponivel"
    if linha["manutencao"]:
        return "manutencao"
    if linha["transferido"]:
        return "transferido"
    return "emuso"


def equipamento_json(linha):
    try:
        categoria_id = int(linha["categoria_id"])
    except (TypeError, ValueError):
        categoria_id = linha["categoria_id"]
    return {
        "id": linha["id"],
        "categoria_id": categoria_id,
        "categoria": linha["categoria_nome"],
        "marca": linha["marca"],
        "num_serie": linha["num_serie"],
        "icone": linha["icone"],
        "status": _status(linha),
        "disponivel": bool(linha["disponivel"]),
        "manutencao": bool(linha["manutencao"]),
        "inativo": bool(linha["inativo"]),
        "transferido": bool(linha["transferido"]),
        "origem": {
            "unidade_id": linha["id_unidade_origem"], "unidade": linha["unidade_origem"],
            "setor_id": linha["id_setor_origem"], "setor": linha["setor_origem"],
        },
        "atual": {
            "unidade_id": linha["id_unidade_atual"], "unidade": linha["unidade_atual"],
            "setor_id": linha["id_setor_atual"], "setor": linha["setor_atual"],
        },
    }


# ------------------------------------------------------------------ movimentações (tabela emprestimos)
SELECT_MOVIMENTACOES = """SELECT
        e.id_emprestimo, e.id_periferico, e.id_usuario, e.data_saida, e.data_devolucao, e.devolvido,
        e.tipo_transfer, e.observacao,
        e.resp_origem, e.tel_resp_origem, e.resp_dest, e.tel_resp_dest, e.unid_dest, e.setor_dest,
        c.categoria AS categoria_nome, p.marca, p.num_serie,
        u.nome_unidade AS unidade_origem, s.nome_setor AS setor_origem
    FROM emprestimos e
    JOIN perifericos p ON e.id_periferico = p.id_periferico
    JOIN categorias c ON p.categoria = c.id_categoria
    LEFT JOIN unidades u ON u.id_unidade = p.id_unidade_origem
    LEFT JOIN setores  s ON s.id_setor   = p.id_setor_origem
    WHERE 1=1"""


def data_iso(valor):
    """O banco guarda 'dd/mm/aaaa hh:mm:ss'; a API devolve ISO 8601 (aaaa-mm-ddThh:mm:ss)."""
    if not valor:
        return None
    try:
        return datetime.strptime(valor, "%d/%m/%Y %H:%M:%S").isoformat()
    except ValueError:
        return valor


def movimentacao_json(linha):
    return {
        "id": linha["id_emprestimo"],
        "data_saida": data_iso(linha["data_saida"]),
        "data_devolucao": data_iso(linha["data_devolucao"]),
        "devolvido": bool(linha["devolvido"]),
        "tipo_transfer": linha["tipo_transfer"],
        "observacao": linha["observacao"],
        "id_usuario": linha["id_usuario"],
        "equipamento": {
            "id": linha["id_periferico"],
            "categoria": linha["categoria_nome"],
            "marca": linha["marca"],
            "num_serie": linha["num_serie"],
            "unidade_origem": linha["unidade_origem"],
            "setor_origem": linha["setor_origem"],
        },
        "responsavel_origem": {"nome": linha["resp_origem"], "telefone": linha["tel_resp_origem"]},
        "responsavel_destino": {"nome": linha["resp_dest"], "telefone": linha["tel_resp_dest"]},
        "destino": {"unidade": linha["unid_dest"], "setor": linha["setor_dest"]},
    }
