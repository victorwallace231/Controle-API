# FLF Controle — Documentação da API

API JSON para integração com outros sistemas. Mesma lógica e mesmo banco SQLite do projeto Flask original; o que mudou foi a "porta de entrada": em vez de páginas HTML + sessão/cookie, agora são endpoints JSON + token JWT.

## Convenções

- **Base:** `http://<host>:<porta>` (padrão `127.0.0.1:5000`). Todos os endpoints começam com `/api`.
- **Formato:** requisições com corpo usam `Content-Type: application/json`; respostas são sempre JSON (acentos em UTF-8).
- **Autenticação:** faça login, receba o `access_token` e envie em toda chamada protegida:
  `Authorization: Bearer <access_token>`
- **Erros:** sempre `{"erro": "mensagem em português"}` com o status HTTP adequado.
- **Listas:** `{"total": N, "itens": [...]}`.
- **Datas:** ISO 8601 (`2026-12-02T14:30:00`), horário do servidor.
- **Telefones:** o sistema guarda só dígitos. Pode enviar `(88) 99999-1111`; a API limpa. Exige DDD + número (10 ou 11 dígitos).
- **Exclusões:** são lógicas (o registro fica no banco e o histórico se preserva).

| Status | Quando |
|---|---|
| 200 / 201 | Sucesso / criado |
| 400 | Corpo não é JSON válido |
| 401 | Token ausente, inválido ou expirado; login incorreto |
| 403 | Logado, mas sem permissão para essa operação |
| 404 | Não encontrado |
| 409 | Conflito (e-mail/telefone/nome já existe, ou registro com vínculos) |
| 422 | Dado inválido ou faltando |

## Perfis (role)

`user` (padrão) · `gestor` · `admin`. O perfil é lido do banco a cada chamada: promover ou rebaixar vale imediatamente, sem precisar de novo login.
Na coluna "Quem" abaixo: **logado** = qualquer perfil; **G** = admin ou gestor; **A** = só admin.

## Endpoints

### Autenticação — `/api/auth`

| Método e rota | Quem | Corpo / observações |
|---|---|---|
| `POST /api/auth/register` | público | `nome`, `email`, `telefone`, `senha`, `confirmar_senha` (opcional). → 201 `{usuario}` |
| `POST /api/auth/login` | público | `email`, `senha`, `lembrar` (opcional, `true` = token de 7 dias). → `{access_token, token_type, expires_in, usuario}` |
| `GET /api/auth/me` | logado | Devolve o usuário do token. Serve para o outro sistema validar o token. |
| `POST /api/auth/recuperar-senha` | público | `email`, `telefone`. → `{reset_token, expires_in}` (vale 10 min e só uma vez) |
| `POST /api/auth/redefinir-senha` | público | `reset_token`, `nova_senha` (mín. 4), `confirmar_senha` (opcional) |

Não existe `logout`: o token é "sem estado"; o cliente simplesmente descarta o token.

### Usuários

| Método e rota | Quem | Corpo / observações |
|---|---|---|
| `PATCH /api/usuarios/me` | logado | Qualquer um de: `nome`, `email`, `telefone` |
| `DELETE /api/usuarios/me` | logado | Exclui a própria conta. 409 se o usuário já registrou movimentações. |
| `GET /api/usuarios/me/movimentacoes` | logado | Histórico de movimentações feitas por mim |
| `POST /api/admin/usuarios/promover` | A | `email` → vira admin |
| `POST /api/admin/usuarios/remover-admin` | A | `email` → volta a `user` (a conta `admin@admin.com` é protegida) |
| `PATCH /api/admin/usuarios` | A | `email_ref` (quem alterar) + qualquer de `nome`, `novo_email`, `telefone`, `senha` |

### Equipamentos

| Método e rota | Quem | Corpo / observações |
|---|---|---|
| `GET /api/equipamentos` | logado | Filtros (query string, todos opcionais): `categoria` (id), `status`, `busca` (marca ou nº de série), `unidade_atual` (id), `setor_atual` (id) |
| `GET /api/equipamentos/{id}` | logado | Um equipamento |
| `POST /api/equipamentos` | G | `categoria` (id), `marca`, `num_serie`, `unidade_origem` (id), `setor_origem` (id), `icone` (opcional). Nasce **disponível**, com localização atual = origem. |
| `PATCH /api/equipamentos/{id}` | G | Qualquer de: `categoria`, `marca`, `num_serie`, `icone`, `status`, `unidade_origem` + `setor_origem` (sempre juntos) |
| `DELETE /api/equipamentos/{id}` | G | Marca como inativo (mantém o histórico) |
| `GET /api/equipamentos/{id}/movimentacoes` | logado | Histórico do equipamento |

`status` aceito: `disponivel`, `emuso`, `manutencao`, `inativo`, `transferido` (no filtro, também `todos`).
Em `PATCH`, trocar para `disponivel` também marca as movimentações do equipamento como devolvidas.

Exemplo de resposta:
```json
{"equipamento": {
  "id": 1, "categoria_id": 1, "categoria": "sem categoria", "marca": "dell", "num_serie": "a1",
  "icone": "bi-mouse", "status": "disponivel",
  "disponivel": true, "manutencao": false, "inativo": false, "transferido": false,
  "origem": {"unidade_id": 1, "unidade": "Matriz", "setor_id": 1, "setor": "TI"},
  "atual":  {"unidade_id": 1, "unidade": "Matriz", "setor_id": 1, "setor": "TI"}
}}
```
`marca` e `num_serie` são gravados em minúsculo no cadastro (igual ao sistema original).

### Movimentações (empréstimos, transferências, concertos, baixas)

| Método e rota | Quem | Corpo / observações |
|---|---|---|
| `GET /api/movimentacoes` | logado | Filtros: `tipo`, `categoria` (id), `busca` (responsável de destino ou nº de série). Mais recentes primeiro. |
| `GET /api/movimentacoes/{id}` | logado | Uma movimentação |
| `GET /api/movimentacoes/tipos` | logado | Lista os tipos aceitos |
| `POST /api/movimentacoes` | logado | Veja abaixo. Registra e **já atualiza** o status/localização do equipamento. |
| `PATCH /api/movimentacoes/{id}` | G | `responsavel_destino` e/ou `tel_responsavel_destino` |

Corpo do `POST`:

| Campo | Obrigatório | Descrição |
|---|---|---|
| `id_periferico` | sim | id do equipamento |
| `tipo_transfer` | sim | um dos tipos da tabela abaixo (sem diferença de maiúsculas/acentos) |
| `responsavel` | sim | quem está entregando/registrando |
| `tel_responsavel` | não | telefone de quem entrega |
| `responsavel_destino`, `tel_responsavel_destino` | não | quem recebe |
| `unid_dest`, `setor_dest` | não, mas juntos | ids do destino. Vazio = equipamento mantém a localização atual |
| `observacao` | não | texto livre |

| `tipo_transfer` | Equipamento fica |
|---|---|
| Transferencia de Unidade · Transferência de Localização | indisponível, marcado como transferido |
| Remessa para Concerto | em manutenção |
| Retorno de Concerto · Retorno de Empréstimo | disponível |
| Baixa por Defeito · Baixa por fora de uso/obsoleto | inativo |
| Empréstimo · Evento | em uso |

### Categorias, ícones, unidades e setores

| Método e rota | Quem | Corpo / observações |
|---|---|---|
| `GET /api/categorias` | logado | |
| `POST /api/categorias` | G | `nome` |
| `PATCH /api/categorias/{id}` | G | `nome` |
| `DELETE /api/categorias/{id}` | G | Equipamentos dela vão para a categoria 1 ("sem categoria"). A categoria 1 não pode ser alterada nem excluída. |
| `GET /api/icones` | logado | Ícones do Bootstrap Icons |
| `POST /api/icones` | G | `classe` (ex.: `bi-mouse2` ou `mouse2`), `nome` (opcional) |
| `GET /api/unidades` | logado | `?incluir_excluidas=1` para listar também as excluídas |
| `POST /api/unidades` | G | `nome`. Se existia e foi excluída, é reativada com o mesmo id (`"reativada": true`) |
| `PATCH /api/unidades/{id}` | G | `nome` |
| `DELETE /api/unidades/{id}` | G | Os setores da unidade também são excluídos |
| `GET /api/setores` | logado | `?id_unidade=` e `?incluir_excluidas=1` |
| `POST /api/setores` | G | `id_unidade`, `nome` (nomes iguais em unidades diferentes são permitidos) |
| `PATCH /api/setores/{id}` | G | `nome` e/ou `id_unidade` (mover o setor leva junto os equipamentos dele) |
| `DELETE /api/setores/{id}` | G | |

### Dashboard

`GET /api/dashboard` (logado) → `{"resumo": {"total", "disponiveis", "em_uso", "manutencao"}, "movimentacoes": [...]}`. Opcional: `?limite=10`.

### Utilitários

`GET /api/health` → `{"status": "ok"}` (público, para monitoramento).

## Exemplo rápido (curl)

```bash
# 1. login
curl -s -X POST http://127.0.0.1:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@admin.com","senha":"SUA_SENHA"}'
# -> copie o access_token

# 2. listar equipamentos disponíveis
curl -s "http://127.0.0.1:5000/api/equipamentos?status=disponivel" \
  -H "Authorization: Bearer SEU_TOKEN"

# 3. registrar um empréstimo
curl -s -X POST http://127.0.0.1:5000/api/movimentacoes \
  -H "Authorization: Bearer SEU_TOKEN" -H "Content-Type: application/json" \
  -d '{"id_periferico":1,"tipo_transfer":"Empréstimo","responsavel":"Ana","responsavel_destino":"Bruno","tel_responsavel_destino":"88933334444"}'
```

## De-para: rotas antigas → API

| Antiga (Flask/HTML) | Nova |
|---|---|
| `/cadastro` | `POST /api/auth/register` |
| `/login`, `/logout` | `POST /api/auth/login` (logout = descartar o token) |
| `/recuperar_senha`, `/redefinir_senha` | `POST /api/auth/recuperar-senha`, `POST /api/auth/redefinir-senha` |
| `/dashboard` | `GET /api/dashboard` |
| `/equipamentos` (POST com filtros) | `GET /api/equipamentos?...` |
| `/create_item`, `/update_item`, `/deleteitem` | `POST`, `PATCH`, `DELETE /api/equipamentos` |
| `/create_emprestimo` | `POST /api/movimentacoes` |
| `/verifica_emprestimos` | `GET /api/movimentacoes?...` |
| `/verifica_1emprestimo` | `GET /api/equipamentos/{id}/movimentacoes` |
| `/update_emprestimo` | `PATCH /api/movimentacoes/{id}` |
| `/user_historico` | `GET /api/usuarios/me/movimentacoes` |
| `/updateuser`, `/deleteuser` | `PATCH`, `DELETE /api/usuarios/me` |
| `/updatetoadmin`, `/removeadmin`, `/update_user_adm` | `/api/admin/usuarios/promover`, `/remover-admin`, `PATCH /api/admin/usuarios` |
| `/create_categoria`, `/update_categoria`, `/delete_categoria` | `POST`, `PATCH`, `DELETE /api/categorias` |
| `/create_icone` | `POST /api/icones` |
| `/unidades_setores`, `/create_unidade`, `/update_unidade`, `/delete_unidade`, `/create_setor`, `/update_setor`, `/delete_setor` | `GET/POST/PATCH/DELETE /api/unidades` e `/api/setores` |

## Diferenças em relação ao sistema antigo

Correções de bugs que existiam nas rotas originais:
- **Editar movimentação** gravava em colunas que não existem no banco (`responsavel`, `tel_responsavel`) e sempre dava erro. Agora altera o responsável de destino (o que o formulário antigo exibia).
- **Excluir a própria conta** usava a coluna errada (`user_email`) e dava erro.
- **Busca de movimentações** tinha um `OR` sem parênteses que anulava os outros filtros.
- **Histórico de um equipamento** (`verifica_1emprestimo`) não exigia login. Agora exige.
- **`tipo_transfer` desconhecido** deixava o equipamento "disponível" em silêncio. Agora retorna 422.
- Movimentação para equipamento inexistente dava erro 500; agora 404.

Outras mudanças de comportamento:
- Sessão/cookie → token JWT. O perfil continua sendo checado no banco a cada chamada.
- A recuperação de senha agora gera um token de uso único (antes era uma flag na sessão).
- Datas voltam em ISO 8601 (o banco continua guardando `dd/mm/aaaa hh:mm:ss`, nada foi migrado).
- Dados inválidos agora retornam 422 com mensagem, em vez de `flash` + redirecionamento.
