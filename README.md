# FLF Controle — API

API JSON do sistema de controle de periféricos do N.T.I. (Faculdade Luciano Feijão). É a versão do projeto Flask original preparada para integração com outros sistemas: mesmas regras de negócio e **mesmo banco SQLite** (`database_controle.db`), mas sem telas HTML e com autenticação por token JWT.

**Endpoints, formatos e exemplos: veja [`API.md`](API.md).**

## Tecnologias
Python 3 · Flask · SQLite · PyJWT · Flask-CORS (opcional) · Waitress (produção)

## Como executar

1. Crie e ative um ambiente virtual:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Instale as dependências:
   ```powershell
   python -m pip install -r requirements.txt
   ```
3. Copie `.env.example` para `.env` e preencha `FLASK_SECRET_KEY` (a chave que assina os tokens):
   ```powershell
   Copy-Item .env.example .env
   py -c "import secrets; print(secrets.token_hex(32))"
   ```
4. Inicie:
   ```powershell
   py app.py
   ```
   A API sobe em `http://127.0.0.1:5000`. Teste: `GET /api/health`.

### Configuração (`.env`)

| Variável | Para que serve |
|---|---|
| `APP_ENV` | `development` (padrão) ou `production` (usa Waitress e **exige** `FLASK_SECRET_KEY`) |
| `FLASK_SECRET_KEY` | Chave que assina os tokens. Trocar invalida todos os tokens já emitidos. |
| `JWT_EXPIRA_MINUTOS` / `JWT_LEMBRAR_DIAS` | Validade do token (padrão 480 min / 7 dias com `lembrar: true`) |
| `CORS_ORIGINS` | Sites autorizados a chamar a API pelo navegador (separados por vírgula). Vazio = CORS desligado; chamadas servidor-para-servidor funcionam normalmente. |
| `HOST` / `PORT` | Endereço e porta. Para outro servidor acessar esta máquina, use `HOST=0.0.0.0` **somente** com HTTPS/firewall planejados com a TI. |

Em produção, use HTTPS (token JWT em HTTP puro pode ser interceptado) e faça backup do `database_controle.db`.

## Testes

```powershell
python -m unittest discover -s tests -v
```
Os testes rodam numa **cópia temporária** do banco; o arquivo real não é alterado.

## Estrutura

- `app.py` — cria a aplicação, registra as rotas e padroniza os erros em JSON
- `auth.py` — token JWT e controle de permissão (`login_required`, `role_required`)
- `banco.py` — conexão e migrações do SQLite (igual ao projeto original)
- `utils.py` / `serializadores.py` — validações e conversão das linhas do banco em JSON
- `routes/` — um arquivo por grupo de endpoints (auth, usuários, equipamentos, movimentações, categorias, ícones, localizações, dashboard)
- `resetar_banco.py` — zera o banco para produção (igual ao original)
- `tests/` — testes automatizados

## Banco de dados
O arquivo `database_controle.db` incluído tem só o usuário `admin@admin.com` e os ícones iniciais. **Não substitua um banco que já tenha dados recentes**; use o seu banco atual ao lado do `banco.py`. Nenhuma migração nova foi criada: o esquema é o mesmo do projeto original.
