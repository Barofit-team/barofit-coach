# Barofit AI Coach - Idempotency API

## 1. Overview

Idempotency prevents duplicate conversation storage
and duplicate weekly usage charges when a client
retries the same successfully completed request.

## 2. Configuration

USE_PERSISTENT_SESSIONS=true
USE_USAGE_LIMITS=true
USE_IDEMPOTENCY=true

Idempotency is disabled by default.

The current implementation supports local mock API
mode and a single server process.

## 3. Supported Endpoints

POST /api/v1/chat

POST /api/v1/chat/stream

Both endpoints share the same request fingerprint.

## 4. Request Header

Idempotency-Key: 550e8400-e29b-41d4-a716-446655440000

The key is optional for backward compatibility.

Clients should generate one UUID v4 per logical
user request.

Allowed characters: A-Z, a-z, 0-9, underscore, hyphen.

Length: 16 to 128 characters.

## 5. Request Body

{
  "message": "내일 운동 루틴 추천해줘",
  "session_id": null
}

The original key and request body must be retained
when retrying the same request.

If the original session_id was null, a retry must
also use null even if the server assigned a session ID.

## 6. Request Fingerprint

SHA-256 is calculated from canonical JSON containing:

- operation
- version
- normalized message
- original session_id

REST and SSE share the same fingerprint.

## 7. Database Schema

SQLite Schema Version: 3

Table: chat_idempotency_requests

Composite primary key:

- user_id
- idempotency_key

Additional fields:

- request_hash
- attempt_id
- status
- session_id
- response_json
- created_at
- updated_at

## 8. Request States

processing: Request execution in progress.

completed: Successful response persisted.

failed: Unfinished or failed request, eligible for retry.

deleted: Associated conversation was deleted.

Each retry of a failed request receives a new attempt_id.

## 9. Request Processing

| Condition | Result |
|---|---|
| No key | Legacy behavior |
| New key | Execute |
| Same key and payload, processing | HTTP 409 |
| Same key and payload, completed | Replay |
| Same key and payload, failed | Retry |
| Same key, different payload | HTTP 409 |
| Deleted request | HTTP 404 |
| New request, quota exhausted | HTTP 429 |
| Completed request, quota exhausted | Replay |
| Key supplied when feature disabled | HTTP 403 |

## 10. Atomic Persistence

Successful completion includes one SQLite transaction:

1. User message insertion.
2. Assistant message and routine card insertion.
3. Session metadata update.
4. Weekly usage commitment.
5. Idempotency response persistence.

A failed transaction must not partially commit these
operations.

## 11. Replay Behavior

Completed responses are replayed without a new
application-level LLM execution or usage charge.

REST responses retain the original ChatResponse format.

SSE replay reconstructs start, delta, optional
routine_cards, and done events.

SSE replay response header:

X-Idempotency-Replayed: true

The replay is not a reconstruction of the exact
original network timing or individual token chunks.

## 12. Cross-Channel Recovery

A completed REST request can be replayed through SSE.

A completed SSE request can be replayed through REST.

The original request key and body must be preserved.

## 13. Failure Cleanup

Pending usage reservations and failed idempotency
states are updated in one SQLite transaction.

Completed requests are not changed to failed.

The current cleanup mechanism relies on the trusted
server-side attempt and reservation identifiers.

## 14. Server Restart Recovery

The single-server file lock is acquired before
recovering unfinished requests.

Reserved usage is released.

Processing requests are marked as failed.

Committed usage and completed responses are preserved.

## 15. Conversation Deletion

Deleting a conversation clears the cached response
and marks associated idempotency records as deleted.

Deleting conversations does not refund weekly usage.

## 16. Frontend Integration

Generate one request key per user action.

Retain the original request payload until completion.

Reuse the same key on network errors or uncertain
request completion.

Discard incomplete response text before rendering
a replayed or newly generated answer.

After success or failure, refresh:

GET /api/v1/chat/usage

Do not generate a new key merely because the
network connection was interrupted.

## 17. Security and Limitations

- Current identity is a fixed mock user.
- JWT-based identity and ownership checks are pending.
- Requests without keys are not protected against duplicates.
- New session creation and request binding are separate transactions.
- A process crash between these operations may leave an empty session.
- Post-commit session cache reload can still fail.
- Durable provider-side exactly-once execution is not guaranteed.
- Response retention and key expiration policies are pending.
- Distributed multi-Pod execution is not supported.
- This feature is not approved for production use.

## 18. Verification

Repository, atomic storage, REST and SSE replay,
quota protection, and failure cleanup tests are
included in the automated regression suite.

Actual network and process failure verification
is recorded separately.

See CHAT_ERROR_API.md for retry and error policies.
