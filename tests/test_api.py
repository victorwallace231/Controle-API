"""Testes da API. Rodam numa CÓPIA do banco (o arquivo real não é tocado).

Uso (na pasta do projeto):   python -m unittest discover -s tests -v
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

# Tem que vir ANTES de importar o app: aponta o banco para uma cópia temporária.
_PASTA_TMP = tempfile.mkdtemp()
_BANCO_TMP = os.path.join(_PASTA_TMP, "teste.db")
shutil.copy2(os.path.join(RAIZ, "database_controle.db"), _BANCO_TMP)
os.environ["FLASK_SECRET_KEY"] = "chave-de-teste-" + "x" * 32
os.environ["APP_ENV"] = "development"

import banco  # noqa: E402
banco.CAMINHO_BANCO = _BANCO_TMP

import jwt  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from app import app  # noqa: E402


def tearDownModule():
    shutil.rmtree(_PASTA_TMP, ignore_errors=True)


class BaseAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = app.test_client()
        con = sqlite3.connect(_BANCO_TMP)
        con.execute("UPDATE usuario SET senha_user = ? WHERE id_usuario = 1",
                    (generate_password_hash("admin123"),))
        con.commit()
        con.close()

    # ---- atalhos
    def req(self, metodo, url, token=None, json=None, **kw):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return getattr(self.c, metodo)(url, json=json, headers=headers, **kw)

    def login(self, email, senha, **extra):
        r = self.req("post", "/api/auth/login", json={"email": email, "senha": senha, **extra})
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()["access_token"]

    def admin(self):
        return self.login("admin@admin.com", "admin123")

    def novo_usuario(self, nome, email, tel, senha="senha123"):
        r = self.req("post", "/api/auth/register",
                     json={"nome": nome, "email": email, "telefone": tel, "senha": senha})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["usuario"]

    def montar_local(self, adm, unidade, setor):
        u = self.req("post", "/api/unidades", adm, {"nome": unidade}).get_json()["unidade"]
        s = self.req("post", "/api/setores", adm, {"id_unidade": u["id"], "nome": setor}).get_json()["setor"]
        return u["id"], s["id"]

    def novo_equipamento(self, adm, unidade, setor, marca="Dell", serie="SN1", categoria=1):
        r = self.req("post", "/api/equipamentos", adm, {
            "categoria": categoria, "marca": marca, "num_serie": serie,
            "unidade_origem": unidade, "setor_origem": setor})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()["equipamento"]


class TestBasico(BaseAPI):
    def test_health_e_erros_em_json(self):
        self.assertEqual(self.c.get("/api/health").get_json(), {"status": "ok"})
        r = self.c.get("/api/rota-que-nao-existe")
        self.assertEqual(r.status_code, 404)
        self.assertIn("erro", r.get_json())
        r = self.c.delete("/api/health")
        self.assertEqual(r.status_code, 405)
        self.assertIn("erro", r.get_json())

    def test_sem_token_401(self):
        r = self.c.get("/api/equipamentos")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.headers.get("WWW-Authenticate"), "Bearer")

    def test_corpo_invalido_400(self):
        r = self.c.post("/api/auth/login", data="isso nao e json", content_type="text/plain")
        self.assertEqual(r.status_code, 400)


class TestAuth(BaseAPI):
    def test_cadastro_login_me(self):
        u = self.novo_usuario("Maria Silva", "Maria@Teste.com", "(88) 99999-1111")
        self.assertEqual(u["email"], "maria@teste.com")
        self.assertEqual(u["telefone"], "88999991111")
        self.assertEqual(u["role"], "user")
        self.assertNotIn("senha", str(u).lower())

        r = self.req("post", "/api/auth/login", json={"email": "MARIA@teste.com", "senha": "senha123"})
        self.assertEqual(r.status_code, 200)
        corpo = r.get_json()
        self.assertEqual(corpo["token_type"], "Bearer")
        self.assertEqual(corpo["expires_in"], 480 * 60)
        me = self.req("get", "/api/auth/me", corpo["access_token"]).get_json()["usuario"]
        self.assertEqual(me["email"], "maria@teste.com")

    def test_lembrar_gera_token_longo(self):
        self.novo_usuario("Lembra", "lembra@teste.com", "88999992222")
        r = self.req("post", "/api/auth/login",
                     json={"email": "lembra@teste.com", "senha": "senha123", "lembrar": True})
        self.assertEqual(r.get_json()["expires_in"], 7 * 24 * 3600)

    def test_cadastro_duplicado_e_invalido(self):
        self.novo_usuario("Dup", "dup@teste.com", "88999993333")
        r = self.req("post", "/api/auth/register", json={
            "nome": "Outro", "email": "dup@teste.com", "telefone": "88999994444", "senha": "x1234"})
        self.assertEqual(r.status_code, 409)
        r = self.req("post", "/api/auth/register", json={
            "nome": "Tel", "email": "tel@teste.com", "telefone": "123", "senha": "x1234"})
        self.assertEqual(r.status_code, 422)
        r = self.req("post", "/api/auth/register", json={
            "nome": "Conf", "email": "conf@teste.com", "telefone": "88999995555",
            "senha": "abc", "confirmar_senha": "diferente"})
        self.assertEqual(r.status_code, 422)
        r = self.req("post", "/api/auth/register", json={"nome": "", "email": "x", "telefone": "", "senha": ""})
        self.assertEqual(r.status_code, 422)

    def test_senha_errada_401(self):
        r = self.req("post", "/api/auth/login", json={"email": "admin@admin.com", "senha": "errada"})
        self.assertEqual(r.status_code, 401)
        r = self.req("post", "/api/auth/login", json={"email": "ninguem@x.com", "senha": "errada"})
        self.assertEqual(r.status_code, 401)

    def test_token_adulterado_expirado_e_tipo_errado(self):
        self.assertEqual(self.req("get", "/api/auth/me", "lixo").status_code, 401)
        adm = self.admin()
        self.assertEqual(self.req("get", "/api/auth/me", adm[:-3] + "abc").status_code, 401)
        agora = datetime.now(timezone.utc)
        expirado = jwt.encode({"sub": "1", "type": "access", "exp": agora - timedelta(minutes=1)},
                              app.config["SECRET_KEY"], algorithm="HS256")
        r = self.req("get", "/api/auth/me", expirado)
        self.assertEqual(r.status_code, 401)
        self.assertIn("expirado", r.get_json()["erro"].lower())
        reset = jwt.encode({"sub": "1", "type": "reset", "exp": agora + timedelta(minutes=5)},
                           app.config["SECRET_KEY"], algorithm="HS256")
        self.assertEqual(self.req("get", "/api/auth/me", reset).status_code, 401)
        sem_assinatura = jwt.encode({"sub": "1", "type": "access", "exp": agora + timedelta(minutes=5)},
                                    "outra-chave-qualquer-" + "y" * 20, algorithm="HS256")
        self.assertEqual(self.req("get", "/api/auth/me", sem_assinatura).status_code, 401)

    def test_recuperar_e_redefinir_senha_uso_unico(self):
        self.novo_usuario("Rec", "rec@teste.com", "88999996666", "antiga123")
        r = self.req("post", "/api/auth/recuperar-senha", json={"email": "rec@teste.com", "telefone": "000"})
        self.assertEqual(r.status_code, 401)
        r = self.req("post", "/api/auth/recuperar-senha",
                     json={"email": "rec@teste.com", "telefone": "(88) 99999-6666"})
        self.assertEqual(r.status_code, 200)
        token = r.get_json()["reset_token"]
        # token de reset não serve como token de login
        self.assertEqual(self.req("get", "/api/auth/me", token).status_code, 401)
        # senha curta
        r = self.req("post", "/api/auth/redefinir-senha", json={"reset_token": token, "nova_senha": "123"})
        self.assertEqual(r.status_code, 422)
        r = self.req("post", "/api/auth/redefinir-senha", json={"reset_token": token, "nova_senha": "nova1234"})
        self.assertEqual(r.status_code, 200)
        self.login("rec@teste.com", "nova1234")
        self.assertEqual(self.req("post", "/api/auth/login",
                                  json={"email": "rec@teste.com", "senha": "antiga123"}).status_code, 401)
        # segundo uso do mesmo token é recusado
        r = self.req("post", "/api/auth/redefinir-senha", json={"reset_token": token, "nova_senha": "outra1234"})
        self.assertEqual(r.status_code, 401)


class TestUsuarios(BaseAPI):
    def test_atualizar_proprios_dados(self):
        self.novo_usuario("Joao", "joao@teste.com", "88999997777")
        tk = self.login("joao@teste.com", "senha123")
        r = self.req("patch", "/api/usuarios/me", tk, {"nome": "João Novo", "telefone": "(88) 98888-0000"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["usuario"]["nome"], "João Novo")
        self.assertEqual(r.get_json()["usuario"]["telefone"], "88988880000")
        self.assertEqual(self.req("patch", "/api/usuarios/me", tk, {}).status_code, 422)
        # e-mail já usado por outro
        self.assertEqual(self.req("patch", "/api/usuarios/me", tk, {"email": "admin@admin.com"}).status_code, 409)
        # trocar o próprio e-mail não derruba o token (o token guarda o id)
        r = self.req("patch", "/api/usuarios/me", tk, {"email": "joao2@teste.com"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.req("get", "/api/auth/me", tk).get_json()["usuario"]["email"], "joao2@teste.com")

    def test_excluir_propria_conta(self):
        self.novo_usuario("Sai", "sai@teste.com", "88999998888")
        tk = self.login("sai@teste.com", "senha123")
        self.assertEqual(self.req("delete", "/api/usuarios/me", tk).status_code, 200)
        # token de quem foi excluído deixa de valer
        self.assertEqual(self.req("get", "/api/auth/me", tk).status_code, 401)

    def test_admin_promove_rebaixa_e_edita(self):
        adm = self.admin()
        self.novo_usuario("Promo", "promo@teste.com", "88999990001")
        tk = self.login("promo@teste.com", "senha123")
        self.assertEqual(self.req("post", "/api/admin/usuarios/promover", tk, {"email": "promo@teste.com"}).status_code, 403)

        self.assertEqual(self.req("post", "/api/admin/usuarios/promover", adm, {"email": "nao@existe.com"}).status_code, 404)
        self.assertEqual(self.req("post", "/api/admin/usuarios/promover", adm, {"email": "promo@teste.com"}).status_code, 200)
        # o perfil vale na hora, com o mesmo token
        self.assertEqual(self.req("get", "/api/auth/me", tk).get_json()["usuario"]["role"], "admin")

        self.assertEqual(self.req("post", "/api/admin/usuarios/remover-admin", adm, {"email": "admin@admin.com"}).status_code, 403)
        self.assertEqual(self.req("post", "/api/admin/usuarios/remover-admin", adm, {"email": "promo@teste.com"}).status_code, 200)
        self.assertEqual(self.req("get", "/api/auth/me", tk).get_json()["usuario"]["role"], "user")
        self.assertEqual(self.req("post", "/api/admin/usuarios/remover-admin", adm, {"email": "promo@teste.com"}).status_code, 404)

        r = self.req("patch", "/api/admin/usuarios", adm, {
            "email_ref": "promo@teste.com", "nome": "Promo Editado", "senha": "trocada123"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["usuario"]["nome"], "Promo Editado")
        self.login("promo@teste.com", "trocada123")
        self.assertEqual(self.req("patch", "/api/admin/usuarios", adm, {"email_ref": "x@x.com", "nome": "a"}).status_code, 404)
        self.assertEqual(self.req("patch", "/api/admin/usuarios", adm, {"email_ref": "promo@teste.com"}).status_code, 422)
        self.assertEqual(self.req("patch", "/api/admin/usuarios", adm,
                                  {"email_ref": "promo@teste.com", "novo_email": "admin@admin.com"}).status_code, 409)


class TestCadastrosBase(BaseAPI):
    def test_categorias(self):
        adm = self.admin()
        self.novo_usuario("Comum", "comum.cat@teste.com", "88999990002")
        comum = self.login("comum.cat@teste.com", "senha123")
        self.assertEqual(self.req("post", "/api/categorias", comum, {"nome": "x"}).status_code, 403)

        r = self.req("post", "/api/categorias", adm, {"nome": "  Mouse Gamer "})
        self.assertEqual(r.status_code, 201)
        cat = r.get_json()["categoria"]
        self.assertEqual(cat["nome"], "mouse gamer")
        nomes = [c["nome"] for c in self.req("get", "/api/categorias", comum).get_json()["itens"]]
        self.assertIn("mouse gamer", nomes)

        self.assertEqual(self.req("patch", f"/api/categorias/{cat['id']}", adm, {"nome": "Teclado"}).get_json()["categoria"]["nome"], "teclado")
        self.assertEqual(self.req("patch", "/api/categorias/1", adm, {"nome": "x"}).status_code, 403)
        self.assertEqual(self.req("delete", "/api/categorias/1", adm).status_code, 403)
        self.assertEqual(self.req("patch", "/api/categorias/9999", adm, {"nome": "x"}).status_code, 404)
        self.assertEqual(self.req("patch", f"/api/categorias/{cat['id']}", adm, {"nome": ""}).status_code, 422)

        u, s = self.montar_local(adm, "Unid Cat", "Setor Cat")
        eq = self.novo_equipamento(adm, u, s, "Logi", "CAT1", categoria=cat["id"])
        self.assertEqual(eq["categoria"], "teclado")
        r = self.req("delete", f"/api/categorias/{cat['id']}", adm)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["equipamentos_movidos"], 1)
        eq2 = self.req("get", f"/api/equipamentos/{eq['id']}", adm).get_json()["equipamento"]
        self.assertEqual(eq2["categoria_id"], 1)
        self.assertEqual(self.req("delete", f"/api/categorias/{cat['id']}", adm).status_code, 404)

    def test_icones(self):
        adm = self.admin()
        lista = self.req("get", "/api/icones", adm).get_json()
        self.assertGreaterEqual(lista["total"], 22)
        r = self.req("post", "/api/icones", adm, {"classe": "bi bi-Mouse2", "nome": "Mouse 2"})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(r.get_json()["icone"]["classe"], "bi-mouse2")
        self.assertEqual(self.req("post", "/api/icones", adm, {"classe": "mouse2"}).status_code, 409)
        self.assertEqual(self.req("post", "/api/icones", adm, {"classe": "$$ruim"}).status_code, 400)
        r = self.req("post", "/api/icones", adm, {"classe": "bi-sem-nome"})
        self.assertEqual(r.get_json()["icone"]["nome"], "Sem nome")

    def test_unidades_e_setores(self):
        adm = self.admin()
        self.novo_usuario("Comum2", "comum.loc@teste.com", "88999990003")
        comum = self.login("comum.loc@teste.com", "senha123")
        self.assertEqual(self.req("post", "/api/unidades", comum, {"nome": "x"}).status_code, 403)

        r = self.req("post", "/api/unidades", adm, {"nome": "  Campus   Norte "})
        self.assertEqual(r.status_code, 201)
        u = r.get_json()["unidade"]
        self.assertEqual(u["nome"], "Campus Norte")
        self.assertEqual(self.req("post", "/api/unidades", adm, {"nome": "campus norte"}).status_code, 409)

        r = self.req("post", "/api/setores", adm, {"id_unidade": u["id"], "nome": "Administração"})
        self.assertEqual(r.status_code, 201)
        s = r.get_json()["setor"]
        self.assertEqual(self.req("post", "/api/setores", adm, {"id_unidade": u["id"], "nome": "administração"}).status_code, 409)
        self.assertEqual(self.req("post", "/api/setores", adm, {"id_unidade": 9999, "nome": "X"}).status_code, 404)

        # mesmo nome de setor em outra unidade é permitido
        u2 = self.req("post", "/api/unidades", adm, {"nome": "Campus Sul"}).get_json()["unidade"]
        s2 = self.req("post", "/api/setores", adm, {"id_unidade": u2["id"], "nome": "Administração"}).get_json()["setor"]

        # usuário comum consulta (precisa para montar selects)
        self.assertEqual(self.req("get", "/api/unidades", comum).status_code, 200)
        setores = self.req("get", f"/api/setores?id_unidade={u['id']}", comum).get_json()["itens"]
        self.assertEqual([x["id"] for x in setores], [s["id"]])

        # equipamento na origem para testar mover setor de unidade
        eq = self.novo_equipamento(adm, u["id"], s["id"], "Lenovo", "LOC1")
        r = self.req("patch", f"/api/setores/{s['id']}", adm, {"id_unidade": u2["id"]})
        self.assertEqual(r.status_code, 409)  # u2 já tem "Administração"
        r = self.req("patch", f"/api/setores/{s['id']}", adm, {"nome": "Compras", "id_unidade": u2["id"]})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["equipamentos_origem_atualizados"], 1)
        self.assertEqual(r.get_json()["equipamentos_atuais_atualizados"], 1)
        eq2 = self.req("get", f"/api/equipamentos/{eq['id']}", adm).get_json()["equipamento"]
        self.assertEqual(eq2["origem"]["unidade"], "Campus Sul")
        self.assertEqual(eq2["atual"]["unidade"], "Campus Sul")
        self.assertEqual(self.req("patch", f"/api/setores/{s['id']}", adm, {}).status_code, 422)

        r = self.req("patch", f"/api/unidades/{u['id']}", adm, {"nome": "Campus Sul"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.req("patch", f"/api/unidades/{u['id']}", adm, {"nome": "Campus Leste"}).status_code, 200)

        # exclusão lógica + reativação com o mesmo id
        r = self.req("delete", f"/api/unidades/{u2['id']}", adm)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["setores_excluidos"], 2)
        ativos = [x["id"] for x in self.req("get", "/api/unidades", adm).get_json()["itens"]]
        self.assertNotIn(u2["id"], ativos)
        todos = [x["id"] for x in self.req("get", "/api/unidades?incluir_excluidas=1", adm).get_json()["itens"]]
        self.assertIn(u2["id"], todos)
        r = self.req("post", "/api/unidades", adm, {"nome": "campus sul"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["reativada"])
        self.assertEqual(r.get_json()["unidade"]["id"], u2["id"])
        self.assertEqual(self.req("delete", f"/api/unidades/{u2['id']}", adm).status_code, 200)
        self.assertEqual(self.req("delete", f"/api/unidades/{u2['id']}", adm).status_code, 404)
        self.assertEqual(self.req("delete", f"/api/setores/{s2['id']}", adm).status_code, 404)  # já excluído junto


class TestEquipamentosEMovimentacoes(BaseAPI):
    def test_ciclo_completo(self):
        adm = self.admin()
        self.novo_usuario("Gestor", "gestor@teste.com", "88999990010")
        self.novo_usuario("Comum3", "comum3@teste.com", "88999990011")
        con = sqlite3.connect(_BANCO_TMP)
        con.execute("UPDATE usuario SET role = 'gestor' WHERE email_user = 'gestor@teste.com'")
        con.commit()
        con.close()
        gestor = self.login("gestor@teste.com", "senha123")
        comum = self.login("comum3@teste.com", "senha123")

        ua, sa = self.montar_local(adm, "Matriz", "TI")
        ub, sb = self.montar_local(adm, "Filial", "Recepção")

        # permissões
        corpo = {"categoria": 1, "marca": "X", "num_serie": "Y", "unidade_origem": ua, "setor_origem": sa}
        self.assertEqual(self.req("post", "/api/equipamentos", comum, corpo).status_code, 403)
        self.assertEqual(self.req("post", "/api/equipamentos", gestor, corpo).status_code, 201)

        # validações
        self.assertEqual(self.req("post", "/api/equipamentos", adm, {**corpo, "categoria": 9999}).status_code, 422)
        self.assertEqual(self.req("post", "/api/equipamentos", adm, {**corpo, "setor_origem": sb}).status_code, 422)  # setor de outra unidade
        self.assertEqual(self.req("post", "/api/equipamentos", adm, {**corpo, "marca": ""}).status_code, 422)
        self.assertEqual(self.req("post", "/api/equipamentos", adm, {**corpo, "categoria": "abc"}).status_code, 422)

        eq = self.novo_equipamento(adm, ua, sa, "  Dell  ", "ABC-123")
        self.assertEqual(eq["marca"], "dell")
        self.assertEqual(eq["num_serie"], "abc-123")
        self.assertEqual(eq["status"], "disponivel")
        self.assertEqual(eq["icone"], "bi-pc-display")
        self.assertEqual(eq["origem"]["unidade"], "Matriz")
        self.assertEqual(eq["atual"]["setor"], "TI")
        eid = eq["id"]

        # tipos
        tipos = self.req("get", "/api/movimentacoes/tipos", comum).get_json()["itens"]
        self.assertIn("Empréstimo", tipos)

        base = {"id_periferico": eid, "responsavel": "Ana", "tel_responsavel": "(88) 91111-2222",
                "responsavel_destino": "Bruno", "tel_responsavel_destino": "88933334444"}

        def mover(tipo, **extra):
            r = self.req("post", "/api/movimentacoes", comum, {**base, "tipo_transfer": tipo, **extra})
            self.assertEqual(r.status_code, 201, r.get_json())
            return r.get_json()

        # empréstimo com mudança de local
        r = mover("empréstimo", unid_dest=ub, setor_dest=sb, observacao="reunião")
        self.assertEqual(r["equipamento"]["status"], "emuso")
        self.assertEqual(r["equipamento"]["atual"]["unidade"], "Filial")
        self.assertEqual(r["equipamento"]["origem"]["unidade"], "Matriz")  # origem não muda
        mv = r["movimentacao"]
        self.assertEqual(mv["tipo_transfer"], "Empréstimo")               # nome oficial
        self.assertEqual(mv["destino"], {"unidade": "Filial", "setor": "Recepção"})
        self.assertEqual(mv["responsavel_origem"]["telefone"], "88911112222")
        self.assertEqual(mv["id_usuario"], self.req("get", "/api/auth/me", comum).get_json()["usuario"]["id"])
        self.assertRegex(mv["data_saida"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

        # retorno de empréstimo sem destino: mantém local atual, volta a disponível
        r = mover("RETORNO DE EMPRESTIMO")
        self.assertEqual(r["equipamento"]["status"], "disponivel")
        self.assertEqual(r["equipamento"]["atual"]["unidade"], "Filial")
        self.assertEqual(r["movimentacao"]["destino"], {"unidade": "", "setor": ""})

        r = mover("Remessa para Concerto")
        self.assertEqual(r["equipamento"]["status"], "manutencao")
        r = mover("Retorno de Concerto")
        self.assertEqual(r["equipamento"]["status"], "disponivel")
        r = mover("Transferência de Localização", unid_dest=ua, setor_dest=sa)
        self.assertEqual(r["equipamento"]["status"], "transferido")
        self.assertTrue(r["equipamento"]["transferido"])
        self.assertEqual(r["equipamento"]["atual"]["unidade"], "Matriz")
        r = mover("Retorno de Empréstimo")
        self.assertEqual(r["equipamento"]["status"], "disponivel")
        self.assertFalse(r["equipamento"]["transferido"])

        # filtros de equipamento
        mover("Evento")
        def ids(qs):
            return [e["id"] for e in self.req("get", "/api/equipamentos" + qs, comum).get_json()["itens"]]
        self.assertIn(eid, ids("?status=emuso"))
        self.assertNotIn(eid, ids("?status=disponivel"))
        self.assertIn(eid, ids("?busca=ABC-1"))
        self.assertIn(eid, ids("?busca=dell&categoria=1"))
        self.assertNotIn(eid, ids("?busca=naoexiste"))
        self.assertIn(eid, ids(f"?unidade_atual={ua}&setor_atual={sa}"))
        self.assertNotIn(eid, ids(f"?unidade_atual={ub}"))
        self.assertEqual(ids("?categoria=abc"), [])
        self.assertEqual(self.req("get", "/api/equipamentos?status=bobagem", comum).status_code, 422)

        # erros de movimentação
        self.assertEqual(self.req("post", "/api/movimentacoes", comum, {**base, "tipo_transfer": "inventado"}).status_code, 422)
        self.assertEqual(self.req("post", "/api/movimentacoes", comum, {**base, "tipo_transfer": ""}).status_code, 422)
        self.assertEqual(self.req("post", "/api/movimentacoes", comum, {**base, "id_periferico": 9999, "tipo_transfer": "Evento"}).status_code, 404)
        self.assertEqual(self.req("post", "/api/movimentacoes", comum, {**base, "tipo_transfer": "Evento", "unid_dest": ua}).status_code, 422)
        self.assertEqual(self.req("post", "/api/movimentacoes", comum, {**base, "tipo_transfer": "Evento", "unid_dest": ua, "setor_dest": sb}).status_code, 422)
        self.assertEqual(self.req("post", "/api/movimentacoes", comum, {**base, "tipo_transfer": "Evento", "tel_responsavel": "12"}).status_code, 422)
        self.assertEqual(self.req("post", "/api/movimentacoes", comum, {**base, "responsavel": "", "tipo_transfer": "Evento"}).status_code, 422)
        # falha não pode deixar o equipamento pela metade
        eq_atual = self.req("get", f"/api/equipamentos/{eid}", comum).get_json()["equipamento"]
        self.assertEqual(eq_atual["status"], "emuso")

        # listagem/filtros de movimentação (inclui o bug do OR sem parênteses)
        eq_outro = self.novo_equipamento(adm, ua, sa, "HP", "ZZZ-999")
        self.req("post", "/api/movimentacoes", comum, {
            "id_periferico": eq_outro["id"], "responsavel": "Carla", "tipo_transfer": "Baixa por Defeito",
            "responsavel_destino": "Daniel"})
        r = self.req("get", "/api/movimentacoes?tipo=Evento", comum).get_json()
        self.assertTrue(r["total"] >= 1)
        self.assertTrue(all(m["tipo_transfer"] == "Evento" for m in r["itens"]))
        r = self.req("get", "/api/movimentacoes?tipo=baixa por defeito&busca=daniel", comum).get_json()
        self.assertEqual(r["total"], 1)
        r = self.req("get", "/api/movimentacoes?tipo=Evento&busca=daniel", comum).get_json()
        self.assertEqual(r["total"], 0)   # com o bug antigo (OR solto) isso traria resultados errados
        r = self.req("get", "/api/movimentacoes?busca=zzz-999", comum).get_json()
        self.assertEqual(r["total"], 1)
        self.assertEqual(self.req("get", "/api/movimentacoes?tipo=xpto", comum).status_code, 422)
        ids_mov = [m["id"] for m in self.req("get", "/api/movimentacoes", comum).get_json()["itens"]]
        self.assertEqual(ids_mov, sorted(ids_mov, reverse=True))

        # baixa por defeito deixou o outro equipamento inativo
        self.assertEqual(self.req("get", f"/api/equipamentos/{eq_outro['id']}", comum).get_json()["equipamento"]["status"], "inativo")

        # histórico do equipamento e do usuário
        hist = self.req("get", f"/api/equipamentos/{eid}/movimentacoes", comum).get_json()
        self.assertEqual(hist["total"], 7)
        self.assertEqual(self.req("get", "/api/equipamentos/9999/movimentacoes", comum).status_code, 404)
        self.assertEqual(self.c.get(f"/api/equipamentos/{eid}/movimentacoes").status_code, 401)  # antes não exigia login
        meu = self.req("get", "/api/usuarios/me/movimentacoes", comum).get_json()
        self.assertEqual(meu["total"], 8)
        self.assertEqual(self.req("get", "/api/usuarios/me/movimentacoes", gestor).get_json()["total"], 0)

        # editar movimentação (só admin/gestor)
        mid = hist["itens"][0]["id"]
        self.assertEqual(self.req("patch", f"/api/movimentacoes/{mid}", comum, {"responsavel_destino": "X"}).status_code, 403)
        r = self.req("patch", f"/api/movimentacoes/{mid}", gestor,
                     {"responsavel_destino": "Novo Nome", "tel_responsavel_destino": "(88) 97777-6666"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()["movimentacao"]["responsavel_destino"], {"nome": "Novo Nome", "telefone": "88977776666"})
        self.assertEqual(self.req("patch", f"/api/movimentacoes/{mid}", gestor, {}).status_code, 422)
        self.assertEqual(self.req("patch", "/api/movimentacoes/9999", gestor, {"responsavel_destino": "X"}).status_code, 404)
        self.assertEqual(self.req("get", f"/api/movimentacoes/{mid}", comum).get_json()["movimentacao"]["responsavel_destino"]["nome"], "Novo Nome")
        self.assertEqual(self.req("get", "/api/movimentacoes/9999", comum).status_code, 404)

        # usuário com movimentações não pode excluir a conta (vínculo)
        self.assertEqual(self.req("delete", "/api/usuarios/me", comum).status_code, 409)

        # dashboard
        d = self.req("get", "/api/dashboard", comum).get_json()
        total = self.req("get", "/api/equipamentos", comum).get_json()["itens"]
        self.assertEqual(d["resumo"]["total"], len(total))
        self.assertEqual(d["resumo"]["disponiveis"], sum(1 for e in total if e["status"] == "disponivel"))
        self.assertEqual(d["resumo"]["manutencao"], sum(1 for e in total if e["status"] == "manutencao"))
        self.assertEqual(d["resumo"]["em_uso"], sum(1 for e in total if e["status"] in ("emuso", "transferido")))
        self.assertEqual(len(self.req("get", "/api/dashboard?limite=2", comum).get_json()["movimentacoes"]), 2)
        self.assertEqual(self.req("get", "/api/dashboard?limite=abc", comum).status_code, 422)

    def test_editar_e_excluir_equipamento(self):
        adm = self.admin()
        u, s = self.montar_local(adm, "Unid Edit", "Setor Edit")
        u2, s2 = self.montar_local(adm, "Unid Edit 2", "Setor Edit 2")
        eq = self.novo_equipamento(adm, u, s, "Acer", "ED1")
        eid = eq["id"]

        self.assertEqual(self.req("patch", f"/api/equipamentos/{eid}", adm, {}).status_code, 422)
        self.assertEqual(self.req("patch", "/api/equipamentos/9999", adm, {"marca": "x"}).status_code, 404)
        r = self.req("patch", f"/api/equipamentos/{eid}", adm, {"marca": "Asus", "icone": "bi-laptop"})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual((r.get_json()["equipamento"]["marca"], r.get_json()["equipamento"]["icone"]), ("Asus", "bi-laptop"))
        r = self.req("patch", f"/api/equipamentos/{eid}", adm, {"icone": "bi-nao-existe"})
        self.assertEqual(r.get_json()["equipamento"]["icone"], "bi-pc-display")  # ícone inválido vira o padrão
        self.assertEqual(self.req("patch", f"/api/equipamentos/{eid}", adm, {"unidade_origem": u2}).status_code, 422)
        self.assertEqual(self.req("patch", f"/api/equipamentos/{eid}", adm, {"unidade_origem": u2, "setor_origem": s}).status_code, 422)
        r = self.req("patch", f"/api/equipamentos/{eid}", adm, {"unidade_origem": u2, "setor_origem": s2})
        self.assertEqual(r.get_json()["equipamento"]["origem"]["unidade"], "Unid Edit 2")
        self.assertEqual(self.req("patch", f"/api/equipamentos/{eid}", adm, {"categoria": 9999}).status_code, 422)
        self.assertEqual(self.req("patch", f"/api/equipamentos/{eid}", adm, {"status": "voando"}).status_code, 422)

        for status in ("manutencao", "emuso", "transferido", "inativo", "disponivel"):
            r = self.req("patch", f"/api/equipamentos/{eid}", adm, {"status": status})
            self.assertEqual(r.get_json()["equipamento"]["status"], status, status)
        # "todos" = manter status; sem outro campo não há o que atualizar
        self.assertEqual(self.req("patch", f"/api/equipamentos/{eid}", adm, {"status": "todos"}).status_code, 422)

        # voltar para disponível marca movimentações como devolvidas
        self.req("post", "/api/movimentacoes", adm, {"id_periferico": eid, "responsavel": "A", "tipo_transfer": "Empréstimo"})
        self.req("patch", f"/api/equipamentos/{eid}", adm, {"status": "disponivel"})
        hist = self.req("get", f"/api/equipamentos/{eid}/movimentacoes", adm).get_json()["itens"]
        self.assertTrue(all(m["devolvido"] for m in hist))

        # exclusão lógica mantém histórico
        self.assertEqual(self.req("delete", f"/api/equipamentos/{eid}", adm).status_code, 200)
        eq2 = self.req("get", f"/api/equipamentos/{eid}", adm).get_json()["equipamento"]
        self.assertEqual(eq2["status"], "inativo")
        self.assertEqual(self.req("get", f"/api/equipamentos/{eid}/movimentacoes", adm).get_json()["total"], 1)
        self.assertEqual(self.req("delete", "/api/equipamentos/9999", adm).status_code, 404)


if __name__ == "__main__":
    unittest.main()
