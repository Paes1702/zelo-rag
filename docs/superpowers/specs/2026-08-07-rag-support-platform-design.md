# Zelo — Plataforma de Chatbot de Suporte com RAG (self-hosted)

Data: 2026-08-07
Status: aprovado para planejamento de implementação

## Contexto e objetivo

Plataforma multi-tenant de chatbot de suporte técnico/atendimento ao cliente,
baseada em RAG, 100% self-hosted (sem APIs de IA pagas). LLM e embeddings
rodam localmente via Ollama. Intenção comercial: vender a solução para
empresas, cada uma como um tenant com base de conhecimento isolada. Tudo
dockerizado, sobe com `docker compose up`.

## Escala e suposições

- Escala alvo: dezenas a poucas centenas de tenants (não milhares) — sustenta
  a escolha de 1 collection do Qdrant por tenant e rate limiting in-memory.
- 1 réplica do backend no MVP (sem load balancer horizontal ainda).
- "Painel admin" no MVP é upload/gestão de documentos + configuração do
  tenant — **não** inclui um backoffice de UI para o dono da plataforma
  criar/gerenciar tenants. Criação de tenant no MVP é via script/seed +
  endpoint protegido por uma master key (documentado no README). Evoluir
  para UI de backoffice é trabalho futuro, fora deste MVP.
- Idioma padrão do sistema (prompts, mensagens de fallback) é PT-BR,
  configurável por tenant.
- Máquina/servidor de destino tem GPU NVIDIA dedicada disponível.

## Arquitetura

```
                         ┌─────────────────────────┐
        HTTPS/API-Key    │        FastAPI            │
   ┌────────────────────▶│       (backend)           │
   │  widget.js (chat)   │                            │
   │  admin (upload docs)│  routers/ services/        │
   └────────────────────▶│  repositories/ providers/  │
                          └─────┬──────────┬───────────┘
                                │          │
                    ┌───────────┘          └───────────┐
                    ▼                                   ▼
         ┌──────────────────────┐             ┌──────────────────────┐
         │       Qdrant          │             │      PostgreSQL       │
         │ 1 collection/tenant   │             │ tenants, documents,   │
         │ tenant_<id>           │             │ conversations,        │
         └──────────────────────┘             │ messages, query_logs   │
                    ▲                          └──────────────────────┘
                    │ embeddings
                    ▼
         ┌──────────────────────┐
         │        Ollama          │  (GPU por padrão)
         │  llama3.1:8b (chat)    │
         │  nomic-embed-text      │  ← acessados via LLMProvider /
         └──────────────────────┘     EmbeddingProvider (abstração)
```

Rede interna Docker: só o FastAPI expõe porta pro host. Ollama e Qdrant
ficam apenas na rede interna do compose (sem `ports:` publicado para o
host), reduzindo superfície de ataque.

## Decisões-chave e justificativas

### Isolamento de tenant no Qdrant: 1 collection por tenant

Abordagem escolhida: cada tenant tem sua própria collection no Qdrant,
nomeada `tenant_<tenant_id>`. Alternativa descartada: collection única
compartilhada com filtro por metadado `tenant_id` em toda query.

Justificativa: o requisito de "não pode haver vazamento de contexto entre
tenants" é crítico e deve ser garantido estruturalmente, não por disciplina
de código. Com filtro por metadado, o isolamento depende de todo
desenvolvedor lembrar de aplicar o filtro em toda query, para sempre — um
único endpoint novo, script de debug ou bug de merge que esqueça o filtro
já causa vazamento de dado de um cliente para outro, o tipo de falha que só
aparece em produção. Com collection por tenant, é fisicamente impossível
uma query numa collection retornar vetores de outra. O custo é overhead de
gestão de coleções no onboarding/offboarding de tenant, aceitável na escala
alvo (dezenas a centenas de tenants, não milhões de usuários finais).

### Autenticação: duas API keys por tenant (pública + admin)

Correção de segurança feita na fase de planejamento: uma única key
compartilhada entre widget e admin expõe o tenant a um risco real, porque o
widget roda no navegador de qualquer visitante do site do cliente — a key
fica visível no `widget.js`/aba de rede, e qualquer um poderia extraí-la e
usá-la contra os endpoints de admin (apagar documentos, ler métricas).

Por isso cada tenant tem **duas** keys:

- `public_key`: embutida no `widget.js`, autentica **apenas** `POST /chat`.
  Pode vazar para o visitante do site sem risco além de uso indevido do
  chat (mitigado por rate limiting).
- `admin_key`: usada só na tela de admin (upload/gestão de documentos,
  configuração do tenant, métricas). Nunca é enviada ao navegador do
  visitante final, só ao operador do tenant.

Ambas geradas no onboarding do tenant, armazenadas com hash (`argon2`) na
tabela `tenants` — nunca em texto puro. Não há tabela de usuários/senhas no
MVP; cada key é um segredo único por tenant, não por pessoa. Evoluir para
login usuário/senha por tenant é extensão natural futura, não bloqueia o
MVP.

### GPU por padrão no Ollama

O serviço `ollama` no compose usa `deploy.resources.reservations.devices`
para GPU NVIDIA por padrão, já que o ambiente de destino tem GPU dedicada.
O README documenta explicitamente como remover essa seção para rodar em
CPU (para dev/teste em outra máquina sem GPU).

### Rate limiting in-memory (não Redis)

Rate limiting por API key implementado in-memory (token bucket por
processo, via `slowapi` ou equivalente), suficiente para 1 réplica do
backend no MVP. Não escala corretamente entre múltiplas réplicas — essa
limitação é documentada explicitamente no README. Redis não é introduzido
agora porque não há necessidade real ainda (YAGNI); é o caminho natural de
upgrade se/quando houver múltiplas réplicas.

### Frontend: widget vanilla JS, servido pelo próprio backend

Widget de chat embutível via `<script>` em JS vanilla (sem build step), e
tela de admin também em HTML/JS vanilla simples. Ambos servidos como
arquivos estáticos pelo próprio FastAPI (`StaticFiles`), sem container de
frontend/nginx separado. Justificativa: mantém `docker compose up` mínimo
(menos serviços = menos pontos de falha) e o widget realmente embutível via
script tag, que é o caso de uso principal.

### Anti-alucinação

Cada tenant tem um `min_score` configurável (threshold de similaridade). Se
nenhum chunk recuperado no retrieval ultrapassa esse threshold, o backend
responde com a `fallback_message` configurada do tenant sem chamar o LLM —
evita tanto alucinação quanto custo de inferência desnecessário.

## Abstrações / camadas trocáveis

- `LLMProvider` (interface): `chat(messages, **params)`,
  `stream_chat(messages, **params)`. Implementação inicial:
  `OllamaProvider` (endpoint compatível com OpenAI). Permite trocar por
  vLLM ou outro backend sem alterar código de negócio.
- `EmbeddingProvider` (interface): `embed(texts: list[str]) -> list[vector]`.
  Implementação inicial: `OllamaEmbeddings` (`nomic-embed-text`).
- `VectorStore` (interface): `upsert`, `search`, `delete_by_document`,
  `ensure_collection`, `drop_collection`. Implementação inicial:
  `QdrantStore`.

Modelos de chat e embedding são configuráveis via `.env` (nome do modelo),
não hardcoded.

## Estrutura de pastas

```
zelo-rag/
├── docker-compose.yml
├── .env.example
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py                 # settings via pydantic-settings
│   │   ├── deps.py                   # auth (API key), db session, tenant context
│   │   ├── routers/
│   │   │   ├── chat.py               # POST /chat (SSE stream)
│   │   │   ├── documents.py          # upload/list/delete/reindex
│   │   │   ├── tenants.py            # config do tenant (system prompt, params)
│   │   │   └── metrics.py            # relatório básico por tenant
│   │   ├── services/
│   │   │   ├── ingestion_service.py  # extração → chunking → embedding → upsert
│   │   │   ├── rag_service.py        # retrieval → prompt assembly → geração
│   │   │   └── metrics_service.py
│   │   ├── repositories/             # acesso a Postgres (SQLAlchemy)
│   │   │   ├── tenant_repo.py
│   │   │   ├── document_repo.py
│   │   │   └── conversation_repo.py
│   │   ├── providers/                # abstrações trocáveis
│   │   │   ├── llm/
│   │   │   │   ├── base.py           # interface LLMProvider
│   │   │   │   └── ollama_provider.py
│   │   │   ├── embeddings/
│   │   │   │   ├── base.py           # interface EmbeddingProvider
│   │   │   │   └── ollama_embeddings.py
│   │   │   └── vectorstore/
│   │   │       ├── base.py           # interface VectorStore
│   │   │       └── qdrant_store.py
│   │   ├── models/                   # SQLAlchemy models
│   │   ├── schemas/                  # Pydantic request/response
│   │   └── static/                   # widget.js + admin/ (HTML/JS)
│   ├── scripts/
│   │   └── seed_demo_tenant.py
│   └── tests/
├── ollama/
│   └── entrypoint.sh                 # ollama serve + pull dos modelos configurados
└── requests/
    └── zelo.http                     # exemplos de requests
```

## Fluxo de ingestão

`POST /documents` (multipart, `admin_key` do tenant) → extrai texto
(pypdf/python-docx/markdown, conforme tipo) → chunking com overlap
configurável por tenant → `EmbeddingProvider.embed(chunks)` →
`VectorStore.upsert(collection=tenant_<id>, ...)` com payload
`{document_id, titulo, secao/pagina, texto_chunk}` → grava metadado do
documento no Postgres (status: `processing → ready/failed`).

Reindexação: apaga os pontos daquele `document_id` na collection do tenant
e refaz o pipeline completo. Remoção: apaga do Qdrant + marca `deleted` no
Postgres (soft delete, mantém histórico).

## Fluxo de chat / RAG

`POST /chat` (`public_key`, SSE) → embed da pergunta → `VectorStore.search`
na collection do tenant (top_k configurável) → filtra por `min_score` → se
vazio, retorna a `fallback_message` do tenant sem chamar o LLM → senão
monta o prompt (system prompt do tenant + chunks recuperados + histórico da
conversa) → `LLMProvider.stream_chat(...)` → stream via Server-Sent Events
→ ao final, persiste em `conversations`/`messages` (pergunta, resposta,
chunks usados como fontes, latência).

## Configuração por tenant

Campos configuráveis (tabela `tenants` no Postgres): `system_prompt`,
`assistant_name`, `llm_model`, `temperature`, `top_k`, `chunk_size`,
`chunk_overlap`, `min_score`, `fallback_message`.

## Observabilidade

Toda interação de chat grava em `query_logs`/`messages`: pergunta,
resposta, chunks usados (ids + scores), latência, se caiu em fallback (sem
resposta encontrada) ou não. Endpoint `GET /metrics` por tenant retorna:
nº de conversas, nº de mensagens sem contexto suficiente (fallback rate),
latência média.

## Segurança / requisitos não-funcionais

- Ollama e Qdrant não expostos publicamente — apenas rede interna Docker;
  só o backend FastAPI publica porta no host.
- Rate limiting por API key (in-memory, ver limitação documentada acima).
- Configuração via `.env` / `.env.example` documentado.
- Validação de entrada via Pydantic em todos os endpoints.
- Isolamento de tenant garantido estruturalmente via collections separadas
  no Qdrant (ver decisão acima) — testado explicitamente (tenant A não
  consegue, por nenhum caminho de código, recuperar chunks do tenant B).

## Entregáveis

- `docker-compose.yml`: backend, ollama, qdrant, postgres.
- `Dockerfile` do backend.
- `ollama/entrypoint.sh`: `ollama serve` + pull dos modelos configurados
  (`llama3.1:8b`, `nomic-embed-text` por padrão, nomes configuráveis via
  `.env`) no primeiro boot.
- `README.md`: arquitetura, como subir, como criar tenant (via
  script/endpoint com master key), como fazer upload de documentos, como
  integrar o widget, como trocar de modelo, como habilitar/desabilitar GPU.
- `requests/zelo.http`: exemplos de requests (criação de tenant, upload de
  documento, chat).
- `backend/scripts/seed_demo_tenant.py`: cria tenant demo + documento de
  teste.

## Fora de escopo (MVP)

- UI de backoffice para o dono da plataforma gerenciar tenants (criação via
  script/endpoint + master key no MVP).
- Login usuário/senha por tenant (as duas API keys cobrem autenticação no MVP).
- Rate limiting distribuído entre múltiplas réplicas (requer Redis —
  upgrade futuro).
- Suporte a múltiplos idiomas simultâneos (PT-BR configurável por tenant,
  não multi-idioma dinâmico).
