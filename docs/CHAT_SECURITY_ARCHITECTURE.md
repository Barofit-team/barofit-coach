# Barofit AI Coach Security Architecture

## 1. Trust Boundaries

Frontend
    -> FastAPI Authentication
    -> Authenticated Principal
    -> User-scoped Services
    -> SQLite Repository

Agent
    -> MCP Tool Executor
    -> Mock MCP Server

Backend Credential Context
    -> Future Authenticated Backend Client

## 2. Authentication

JWT signature validation uses RS256.

Signing keys are retrieved from a configured JWKS URL.

Untrusted token-provided key URLs are not used.

Issuer, Audience, expiration, issued-at,
subject UUID and role are validated.

## 3. Authorization

Database access is scoped by the authenticated user ID.

Session authorization applies before cached
session data is returned.

Cross-user session access returns not found.

## 4. Transaction Integrity

Chat messages, successful usage transitions
and Idempotency completion are stored atomically.

Owner consistency is checked during storage.

Failed requests release pending usage reservations.

## 5. Credential Lifecycle

A validated Access Token is separated from
the authenticated principal.

Credential Context uses ContextVar and
a revocable CredentialLease.

Child tasks inheriting the same lease lose access
through that lease after revocation.

The lease does not erase previously copied token values.

## 6. LLM and MCP Isolation

Credentials must not be included in:

- System prompts
- Conversation history
- Tool schemas
- Tool arguments
- Tool result messages
- Application logs
- Persistent chat storage

The current MCP STDIO process is mock-only.

## 7. Fail-closed Policy

Authentication errors do not fall back to mock-user.

Invalid authenticated-mode configurations
must not start successfully.

Missing or expired backend credentials
must not create authorization headers.

## 8. Deployment Restrictions

The current authenticated mode is for local testing.

Production backend access, multi-worker deployment,
distributed storage and Kubernetes secret management
require separate implementation and validation.

## 9. Remaining Security Verification

- Actual TCP/SSE disconnect cleanup
- End-to-end credential leakage inspection
- Trusted backend destination enforcement
- MCP subprocess environment inspection
- JWKS rotation using distinct signing keys
- Startup lock and migration ordering
- Token revocation policy
- Dependency vulnerability assessment
- Full secret scanning

## 10. Repository Policy

Do not commit:

- .env
- SQLite database files
- Private signing keys
- Real access or refresh tokens
- Local runtime logs containing sensitive data

Reference repositories and production infrastructure
must remain unchanged during local development.
