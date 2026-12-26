# SARA — Contrato de Serviço v1

## Princípio

SARA permanece operacional como monólito modular. A fronteira HTTP é uma camada de transporte sobre o mesmo runtime; ela não cria um segundo núcleo nem duplica ARA/ETR/ITR.

## Autenticação

- `GET /health`: público para health-check.
- Demais endpoints: `Authorization: Bearer $SARA_API_TOKEN`.
- Se o token não estiver configurado ou for inválido, endpoints protegidos permanecem fechados e retornam `401 UNAUTHORIZED`.
- O token nunca deve ser enviado ao frontend/browser.

## Endpoints

### GET /health

Resposta 200:

```json
{"status":"ok","ready":true,"version":"3.1.0","protocol":"sara-http/1","invariants_ok":true,"trace_integrity":true,"provenance_integrity":true,"rollback_chain_integrity":true}
```

### GET /v1/capabilities

Retorna identidade federativa, operações versionadas, capability descriptors,
inventário, status, dependências e módulos que ainda dependem de infraestrutura externa.

Operações:
- `sara.cycle@1.0.0`
- `sara.audit@1.0.0`
- `sara.regenerate@1.0.0`
- `sara.state@1.0.0`
- `sara.trace@1.0.0`

### POST /v1/cycle

Request:

```json
{"input":"texto a processar","cycle_id":"opcional-id"}
```

Executa o ciclo regenerativo completo no runtime real e retorna convergência, rollback, estado final, evidência e hash de trace.

### POST /v1/audit

Request:

```json
{"input":"texto a auditar"}
```

Executa ARA Extended nas camadas lexical, estrutural e relacional e devolve evidências das falhas encontradas.

### POST /v1/regenerate

Request:

```json
{"input":"texto a regenerar"}
```

Executa a regeneração semântica real do ARA Extended e retorna regras aplicadas e hash de integridade.

### GET /v1/state

Retorna estado observável do SistemaVivo, histórico, trace, registry e proveniência disponível.

### GET /v1/trace/{cycle_id}

Retorna entradas encadeadas do DecisionTrace daquele ciclo, registros temporais relacionados e integridade de trace/proveniência.

## Erros

Formato único:

```json
{"error":{"code":"...","message":"...","details":{}}}
```

Códigos: `400 INVALID_JSON`, `401 UNAUTHORIZED`, `404 NOT_FOUND`, `422 INVALID_INPUT`, `503 AUTH_NOT_CONFIGURED`, `503 NOT_READY`, `500 INTERNAL_ERROR`.

## Federação

O N07 não controla a lógica interna do ciclo. Ele envia intent/execute pela fronteira de serviço e consome capabilities, health e resultados. `correlationId` / `X-Correlation-ID` é preservado quando fornecido. SARA mantém autoridade sobre identidade, auditoria, regeneração, ética, estratégia, execução, validação, memória, rollback, proveniência e governança interna.

## N04/N06

Os frontends consomem principalmente `/v1/cycle`, podendo consultar `/v1/audit`, `/v1/regenerate`, `/v1/state` e `/v1/trace/{cycle_id}` conforme a função. UX, sessão, streaming de interface, documentos e apresentação permanecem nos frontends; a decisão regenerativa permanece no SARA.

## Estado de infraestrutura externa

IPFS, sandbox isolado, crawlers/scanners externos, APIs jurídicas externas e Transystem externo não são fingidos como ativos. Seus contratos permanecem no inventário e a ativação é bloqueante/explicitamente reportada quando necessária.


---

## Continuity and anti-forgetting operations

SARA exposes a scoped, append-only continuity ledger over its existing RegenerativeMemory authority. The detailed contract, record schema, endpoints, durability states and acceptance evidence are maintained in [SARA Continuity Ledger v1.0.0](SARA_CONTINUITY_LEDGER_V1.md).

- `sara.continuity.record@1.0.0`: append a revision with stable identity, scope, provenance, last confirmed state, evidence, dependencies, blockers, next action and closure condition.
- `sara.continuity.recover@1.0.0`: recover the latest open records for an exact user/agent scope and verify integrity before returning them.
- `sara.continuity.status@1.0.0`: inspect aggregate coverage and storage/durability state without exposing record contents.

The ledger does not create a second memory store. Durable writes require `SARA_MEMORY_PERSIST_PATH`; otherwise durable record creation fails closed. Process-local writes are possible only when explicitly requested and are always labelled non-durable. N07 remains the consumer/orchestrator; SARA retains memory, integrity and provenance ownership.

**Implementation state:** feature branch only; API, unit tests and HTTP tests added. Automatic N07 preflight invocation, production deployment, process-restart verification and cross-nucleus end-to-end recovery remain pending.
