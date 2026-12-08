# Barofit MCP Server

## Overview

The MCP Server exposes nine read-only workout
and coaching tools using the official MCP Python SDK v2.

## SDK

- mcp 2.3.0
- Python 3.12
- STDIO transport

## Run

python -m services.mcp.server

## Available tools

- get_user_profile
- get_exercise_catalog
- get_workout_history
- get_weekly_progress
- get_recommended_routines
- get_weekly_plan
- get_tomorrow_coaching
- get_posture_coaching
- get_weekly_coaching

## Security

- Local environment only
- Mock workout data only
- No direct database access
- No workout plan mutation
- No production API requests
- No credentials exposed in tool arguments

## Architecture

MCP Client
-> MCP Server
-> CoachingRegistry
-> API Client / CoachingService
-> Mock data

## Tests

python -m pytest tests/unit/test_mcp_server.py -v

python -m pytest tests/integration/test_mcp_stdio.py -v

## Current limitations

The Chat API still uses the existing direct registry.

Gemini Agent integration with MCP is planned for STEP 24.

Production authentication, real backend integration,
and network deployment are not enabled.
