# Zelo — Contas de admin, filtro de escopo e redesenho do portal (admin + chat)

Data: 2026-08-15
Status: aprovado para planejamento de implementação

## Contexto e objetivo

Hoje o acesso de administração de cada tenant é uma única `admin_key` opaca,
compartilhada, sem noção de usuário. O painel admin (`static/admin/index.html`)
e o widget de chat (`static/widget.js`) são HTML/JS mínimos, sem estilo, sem
tela de chat dedicada.

Este design substitui a `admin_key` por contas de administrador (e-mail +
senha) com sessão de servidor, permite que qualquer admin de uma empresa
crie/gerencie outros admins da mesma empresa, adiciona um filtro de
relevância no upload de documentos baseado num "escopo" configurável do bot,
e redesenha visualmente o painel admin e cria uma página de chat dedicada.

### Modelo de negócio (contexto que molda algumas decisões)

Cada empresa cliente roda sua própria instalação (`docker compose up`) no
próprio servidor — não é um SaaS multi-tenant compartilhado entre clientes
na mesma máquina. Isso mantém válida (e até reforça) a suposição já
documentada no spec anterior de "1 réplica do backend", inclusive para
sessão: sessão em Postgres local é suficiente, sem necessidade de store
distribuído. A tabela `tenants` continua existindo (não é removida) porque
não atrapalha e mantém a porta aberta para hospedar mais de uma empresa por
instalação no futuro, mas na prática cada instalação terá uma empresa só.

## Fora de escopo

- Fluxo de recuperação de senha por e-mail (sem infraestrutura de SMTP no
  projeto). Mitigado por: qualquer admin pode redefinir a senha de outro
  admin da mesma empresa direto no painel.
- Papéis/permissões diferenciadas entre admins (dono vs membro). Todos os
  admins de uma empresa têm as mesmas permissões.
- Fila assíncrona de ingestão de documentos (upload continua síncrono, como
  hoje). Grandes documentos continuam bloqueando a requisição até terminar.
- Métricas históricas/série temporal (o endpoint de métricas continua sendo
  um retrato do momento atual).
- Geração de logo por IA de imagem (não disponível neste ambiente) — a marca
  é um SVG desenhado à mão (ver "Identidade visual").
- Instalador/script de atualização automatizado para os clientes, rotina de
  backup automatizada — ficam como itens de operação/roadmap, não código
  deste projeto.

## Modelo de dados

### Nova tabela `admin_users`

- `id` (uuid, pk)
- `tenant_id` (fk → tenants, indexado)
- `email` (string, **único globalmente** — login não depende de já saber o
  tenant; um e-mail pertence a exatamente uma empresa)
- `password_hash` (argon2, mesmo `PasswordHasher` já usado em `security.py`)
- `created_at`

Senha mínima de 8 caracteres, validado no schema Pydantic (`min_length=8`),
tanto na criação do primeiro admin quanto na criação de novos admins e na
redefinição de senha — mesmo nível de rigor nos três caminhos.

### Nova tabela `admin_sessions`

- `id` (uuid, pk)
- `admin_user_id` (fk → admin_users, indexado)
- `session_lookup` (sha-256 do token bruto, indexado, único — mesmo padrão
  de `public_key_lookup`/`admin_key_lookup` já usado em `Tenant`: nunca
  guardamos o token bruto no banco)
- `expires_at` (timestamp, atualizado a cada requisição autenticada —
  sessão "desliza"; expira após 7 dias de inatividade)
- `created_at`

O cookie de sessão (`zelo_session`) guarda o token bruto de 32 bytes
(`secrets.token_urlsafe`), `httpOnly`, `SameSite=Lax`, `Path=/`. `Secure` fica
como uma flag de config (`SESSION_COOKIE_SECURE`, default `false`) — muitas
instalações desses clientes não vão ter TLS na frente do backend por padrão,
mas quem tiver deve poder ligar.

`SameSite=Lax` é a proteção contra CSRF: como o painel fala com a API só via
`fetch`/JSON (não formulário com navegação), o navegador não anexa o cookie
em requisição disparada por outro site — não precisa de token CSRF
separado.

### Alterações em `Tenant`

- Remove: `admin_key_hash`, `admin_key_lookup` (coluna e toda a lógica em
  `security.py`/`deps.py`/`build_tenant` associada).
- Adiciona: `bot_scope: str` (texto livre, default `""`). Vazio = sem
  filtro de relevância e sem instrução extra de escopo no prompt.

Migração Alembic cobrindo as três mudanças (nova tabela, nova tabela,
alter tenant) + backfill: tenants existentes sem `bot_scope` ficam com `""`.

## Autenticação e sessão

### Login / logout

- `POST /admin/login` — `{email, password}`. Busca `admin_users` por e-mail
  (indexado), verifica senha com argon2 (`verify_key`, já existe). Sucesso:
  cria uma linha em `admin_sessions`, seta o cookie. Falha: 401 genérico
  (não revela se foi e-mail inexistente ou senha errada).
- `POST /admin/logout` — apaga a linha de `admin_sessions` correspondente ao
  cookie enviado (revogação real e imediata, diferente de JWT) e limpa o
  cookie.
- Rate limiting no login: reaproveita `rate_limiter` (`rate_limit.py`),
  chaveado por e-mail tentado, mesmo padrão já usado pra API keys — protege
  contra força bruta de senha.

### Dependência de autenticação

Nova `get_current_admin(tenant, admin_user)` em `deps.py`, lida a partir do
cookie: hash do token → lookup em `admin_sessions` → checa `expires_at` →
carrega `admin_user` e `tenant` associados → **desliza a expiração** (grava
novo `expires_at`). Substitui `get_tenant_by_admin_key` em todos os routers
que hoje dependem dela (`documents.py`, `tenants.py`, `metrics.py`) — troca
pontual de dependency injection, sem reescrever a lógica de negócio desses
routers.

Autenticação do widget/chat (`get_tenant_by_public_key`, `x-api-key`
pública) **não muda** — continua igual, é um mecanismo separado e não tem
por que virar sessão de usuário.

### Gestão de admins (todos os admins da empresa têm as mesmas permissões)

- `GET /admin/users` — lista os admins do tenant do chamador (e-mail,
  criado em).
- `POST /admin/users` — cria um novo admin pro mesmo tenant do chamador,
  `{email, password}`.
- `DELETE /admin/users/{id}` — remove um admin do tenant do chamador.
  Bloqueado (400) se for o último admin do tenant — nunca deixar a empresa
  sem nenhum admin.
- `POST /admin/users/{id}/reset-password` — define uma nova senha pra outro
  admin do mesmo tenant, `{new_password}`. Não exige a senha antiga (é o
  mecanismo de "esqueci minha senha" já que não há e-mail).

**Trade-off de segurança aceito, documentado explicitamente**: como todos os
admins são pares e qualquer um pode redefinir a senha de qualquer outro, uma
conta de admin comprometida pode sequestrar as demais contas da mesma
empresa. É uma escolha consciente pra evitar depender de infraestrutura de
e-mail — o limite de confiança real é "todo mundo com acesso ao painel de
uma empresa é confiável", igual ao modelo antigo de `admin_key` compartilhada
(uma pessoa com a chave já podia fazer tudo). Não piora o modelo de ameaça
anterior, só o torna auditável (agora dá pra saber *quem* fez o quê).

### Criação do primeiro admin de uma empresa

- `POST /platform/tenants` (protegido por master key, como hoje) passa a
  receber também `{admin_email, admin_password}` e cria o `Tenant` + o
  primeiro `AdminUser` numa transação. Resposta não inclui mais nenhuma
  chave (não existe mais `admin_key`) — só confirma tenant_id e e-mail
  criado.
- `scripts/seed_demo_tenant.py` atualizado da mesma forma: cria tenant demo
  + admin demo com credenciais fixas, impressas no stdout.

## Filtro de relevância no upload de documentos

Em `upload_document` e `reindex_document` (`routers/documents.py`), antes de
chamar `ingestion.ingest_document`:

1. Se `tenant.bot_scope` for vazio → segue sem checagem (comportamento
   atual, sem filtro).
2. Se não for vazio → chama o `LLMProvider` do tenant com um prompt curto:
   escopo configurado + início do texto extraído do documento (não o
   conteúdo inteiro, pra manter rápido) → pede resposta
   `RELEVANTE`/`IRRELEVANTE` + motivo breve.
3. `IRRELEVANTE` → aborta antes de indexar, responde 400 com o motivo (o
   admin vê na tela e pode tentar outro arquivo). Documento **não** é salvo
   como `FAILED` nem `READY` — o registro em `documents` só é criado depois
   que passa nessa checagem, pra não poluir a lista com tentativas
   rejeitadas.
4. Resposta do LLM que não dá pra interpretar como sim/não → **passa** (não
   bloqueia por ambiguidade da IA; falso negativo é pior que falso
   positivo aqui).

Isso adiciona uma chamada extra ao LLM local no caminho de upload (alguns
segundos) — aceitável, upload não é caminho quente como o chat é.

## Modelo: predefinições leve/padrão

`llm_model` do tenant já é configurável (campo existente, `PATCH
/tenants/me`) — não precisa de endpoint novo. A mudança é só na UI: o campo
vira um `<select>` com duas opções pré-cadastradas —
`llama3.1:8b` ("Padrão — recomendado com GPU") e `llama3.2:3b` ("Leve —
recomendado sem GPU/CPU") — mais um campo de texto livre pra avançados que
queiram outro modelo. README ganha uma nota explicando que trocar pra um
modelo ainda não baixado exige `docker compose exec ollama ollama pull
<modelo>` uma vez (não construímos pull automático agora — YAGNI, é uma
operação rara, feita pelo instalador no momento da configuração).

Tarefa de implementação (não é código, é medição): rodar a stack sem GPU
(removendo o bloco `deploy:` do `docker-compose.yml` temporariamente) e
registrar o tempo real de resposta do chat com `llama3.1:8b` e com
`llama3.2:3b`, documentar os números no README em "Running on CPU only" —
pra você saber o que prometer de verdade pra um cliente sem GPU.

## Identidade visual

### Marca

Ícone "Diálogo": duas bolhas de chat sobrepostas (uma a 55% de opacidade,
outra sólida), gradiente `#7c5cff → #5a3cdc`, SVG. Usado como:
favicon do painel e da página de chat, avatar no cabeçalho de ambas as
páginas, ícone dentro do `widget.js`. Wordmark é "Zelo" em peso 800,
sem substituição de letra por ícone (mantém legibilidade).

### Estilo "Moderno/Amigável"

- Paleta: gradiente roxo `#7c5cff → #5a3cdc` como cor de destaque
  (botões, cabeçalhos, mensagens do usuário no chat).
- Cantos bem arredondados (12-20px), sombras suaves coloridas (não cinza
  chapado), sem bordas duras.
- Tema claro (padrão) e tema escuro, mesma linguagem visual nos dois —
  toggle salvo em `localStorage`, disponível na tela de Configurações do
  painel admin. A página de chat herda o tema escolhido (mesma preferência
  de `localStorage`, já que ambas são servidas pelo mesmo domínio/porta).

### Painel admin — estrutura

Menu lateral fixo (sidebar) com 4 seções + tela de login quando não
autenticado:

- **Documentos** — upload, lista com status e motivo de rejeição, reindexar,
  remover.
- **Configurações do bot** — blocos "Identidade" (nome do assistente,
  mensagem de boas-vindas, prompt de sistema, `bot_scope`), "Modelo"
  (predefinições leve/padrão + campo livre, temperatura), "Recuperação"
  (recolhível: top_k, chunk_size, chunk_overlap, min_score, fallback
  message) e o toggle de tema.
- **Métricas** — cards de conversas, mensagens, taxa de fallback, latência
  média (retrato atual).
- **Administradores** — lista, criar, remover, redefinir senha.

Sem build step (mantém a filosofia do projeto: HTML/JS/CSS servidos direto
pelo FastAPI, sem framework/bundler).

### Página de chat — estrutura

Página nova, separada do `widget.js` embarcável (que continua existindo,
inalterado, pra uso embutido em sites de terceiros). Cabeçalho com
avatar/logo + nome do assistente. Mensagem de boas-vindas automática ao
carregar (`"Olá! Eu sou o {assistant_name}. Estou aqui pra tirar suas
dúvidas!"` — gerada a partir do `assistant_name` já configurável, sem campo
novo). Indicador de "pensando": 3 pontinhos com animação CSS
(`@keyframes`, bounce com delay escalonado) enquanto aguarda o primeiro
token do SSE.

## Segurança e testes

Pedido explícito: cobertura rigorosa de segurança, e qualquer vulnerabilidade
encontrada durante a implementação é corrigida e testada de novo ali mesmo,
não fica anotada pra depois.

### Casos de teste automatizados (pytest, além dos já existentes)

- Senha nunca gravada em texto puro; hash argon2 verificado.
- Token de sessão nunca gravado em texto puro no banco (só o lookup hash).
- Sessão expirada é rejeitada; sessão deslogada (`/admin/logout`) não
  autentica mais nada, imediatamente.
- **Isolamento entre tenants**: admin da empresa A não consegue, com sua
  própria sessão válida, ler/alterar/remover documentos, configuração,
  métricas ou lista de admins da empresa B — nem trocando o `id` na URL.
- Login com e-mail inexistente e com senha errada devolvem a mesma resposta
  (não vaza qual dos dois estava errado).
- Rate limiting de login bloqueia após N tentativas.
- Não é possível remover o último admin de uma empresa.
- Filtro de relevância: aceita dentro do escopo, rejeita fora do escopo,
  não filtra quando `bot_scope` vazio, não bloqueia quando a resposta do
  LLM vem ambígua.
- Endpoints admin (`/documents`, `/tenants/me`, `/metrics`, `/admin/users`)
  recusam requisição sem cookie de sessão válido (401), inclusive cookie
  adulterado/aleatório.
- Conteúdo vindo do admin (nome do assistente, prompt, `bot_scope`, título
  de documento) é renderizado no painel/chat sem permitir injeção de HTML/JS
  (usa `textContent`, não `innerHTML`, no JS vanilla das páginas nas partes
  que exibem esse conteúdo).

### Revisão de segurança dedicada

Depois da implementação, antes de considerar pronto: rodar a skill
`security-review` sobre o diff. Qualquer achado é corrigido e a skill roda
de novo até não sobrar achado — não fica achado documentado como "pra
depois".

### Teste manual (fluxo ponta a ponta)

Criar admin → logar → subir documento dentro do escopo → subir documento
fora do escopo (confirmar rejeição com motivo) → conversar na página de
chat nova (confirmar boas-vindas + animação de "pensando") → alternar tema
claro/escuro → criar um segundo admin → redefinir a senha dele → remover
um admin → confirmar que não dá pra remover o último.
