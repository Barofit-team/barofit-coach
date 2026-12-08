# Barofit MCP Agent Integration

## Overview

The Barofit AI Coach supports both direct tool
execution and MCP-based tool execution.

The MCP integration uses a local STDIO subprocess
and exposes nine workout and coaching tools.

## Architecture

Frontend
-> FastAPI Chat API
-> Gemini Agent
-> MCPToolExecutor
-> MCP Client
-> MCP Server
-> CoachingRegistry
-> Mock Workout API

## Environment variables

USE_MOCK_API=true
USE_MOCK_LLM=false
USE_MCP_TOOLS=true
MCP_TIMEOUT=15

## Execution modes

| Mock LLM | MCP Tools | Mode |
|---|---|---|
| true | false | Mock + Direct |
| false | false | Gemini + Direct |
| true | true | Mock + MCP |
| false | true | Gemini + MCP |

## Run Gemini with MCP

USE_MOCK_API=true USE_MOCK_LLM=false USE_MCP_TOOLS=true python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

## API compatibility

Existing Chat API request and response structures
are preserved.

Routine cards are extracted from MCP tool results.

Chat history preserves routine card information
within the current in-memory session.

## Security

- Local mock backend only
- No production database access
- Read-only tools
- Explicit tool allowlist
- Argument validation
- No automatic direct fallback
- API credentials excluded from Git

## Tests

USE_MOCK_API=true USE_MOCK_LLM=true USE_MCP_TOOLS=false python -m pytest tests/unit tests/integration -q

## Limitations

- Real backend authentication is not enabled.
- Sessions are stored in memory.
- Each chat request launches a local MCP subprocess.
- Production concurrency and performance are not verified.
- Streaming and usage limits are not implemented yet.
