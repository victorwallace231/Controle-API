import os
import secrets
import sqlite3

from dotenv import load_dotenv
from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from banco import iniciar_banco
from utils import ErroAPI

# Carrega as configurações locais do arquivo .env, caso exista.
# Em produção, as variáveis também podem ser definidas pelo servidor/Compose.
load_dotenv()

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()


def _erro(mensagem, status):
    resposta = jsonify(erro=mensagem)
    resposta.status_code = status
    if status == 401:
        resposta.headers["WWW-Authenticate"] = "Bearer"
    return resposta


def criar_app():
    secret_key = os.getenv("FLASK_SECRET_KEY", "").strip()
    if not secret_key:
        if APP_ENV == "production":
            raise RuntimeError(
                "FLASK_SECRET_KEY não foi definida. Configure uma chave secreta forte "
                "nas variáveis de ambiente antes de iniciar em produção."
            )
        # Conveniência só para desenvolvimento: a chave muda a cada inicialização,
        # então os tokens emitidos antes de reiniciar o app deixam de valer.
        secret_key = secrets.token_hex(32)
        print(
            "AVISO: FLASK_SECRET_KEY não definida. Foi gerada uma chave temporária; "
            "configure-a no .env para os tokens continuarem válidos entre reinícios."
        )

    app = Flask(__name__)
    app.config.update(SECRET_KEY=secret_key, MAX_CONTENT_LENGTH=1024 * 1024)
    app.json.ensure_ascii = False        # acentos legíveis no JSON
    app.json.sort_keys = False           # mantém a ordem dos campos como escrita no código
    app.url_map.strict_slashes = False   # /api/equipamentos e /api/equipamentos/ funcionam

    # CORS: só é necessário se um site (navegador) de outra origem chamar a API.
    origens = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
    if origens:
        from flask_cors import CORS
        CORS(app, origins=origens, allow_headers=["Authorization", "Content-Type"])

    # ---- blueprints (cada arquivo de routes/ é um grupo de endpoints)
    from routes import (auth_routes, categorias, dashboard, equipamentos, icones,
                        localizacoes, movimentacoes, usuarios)
    for modulo in (auth_routes, usuarios, dashboard, equipamentos, movimentacoes,
                   categorias, icones, localizacoes):
        app.register_blueprint(modulo.bp)

    @app.get("/")
    @app.get("/api")
    def raiz():
        return jsonify(nome="FLF Controle API", versao="1.0", documentacao="Veja API.md")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok")

    # ---- erros sempre em JSON: {"erro": "mensagem"}
    @app.errorhandler(ErroAPI)
    def tratar_erro_api(e):
        return _erro(e.mensagem, e.status)

    @app.errorhandler(HTTPException)
    def tratar_http(e):
        return _erro(e.description, e.code)

    @app.errorhandler(sqlite3.IntegrityError)
    def tratar_integridade(e):
        return _erro("Conflito: o registro viola uma regra de unicidade ou de vínculo com outros dados.", 409)

    @app.errorhandler(Exception)
    def tratar_inesperado(e):
        app.logger.exception("Erro inesperado")
        return _erro("Erro interno do servidor.", 500)

    # Garante as tabelas/colunas novas no banco (só cria o que ainda não existe)
    iniciar_banco()
    return app


app = criar_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000" if APP_ENV != "production" else "8080"))
    host = os.getenv("HOST", "127.0.0.1")

    if APP_ENV == "production":
        # Servidor WSGI de produção (funciona no Windows e Linux).
        from waitress import serve

        print(f"FLF Controle API iniciada pelo Waitress em {host}:{port}")
        serve(app, host=host, port=port)
    else:
        # Servidor de desenvolvimento.
        app.run(debug=True, host=host, port=port)
