# Alumnx AI Assistant

A WhatsApp-style web assistant that answers grounded Alumnx program questions, extracts resume profiles, recommends live jobs through Alumnx Jobs MCP, and presents feedback and usage analytics.

## Run locally
Prerequisites: Python 3.10+ and Node.js.

1. Create and activate a Python virtual environment.
2. Run: python -m pip install -r requirements.txt
3. Run: npm ci
4. Copy .env.example to .env and configure ALUMNX_MCP_URL and GEMINI_API_KEY privately.
5. Run: python -m scripts.import_kb
6. Run: node build.mjs
7. Run: python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
8. Open http://127.0.0.1:8000.

## Architecture
React frontend, FastAPI agent coordinator, local source-grounded knowledge retrieval, Gemini-assisted evaluation, read-only MCP job tools, deterministic resume parsing and skill matching, and SQLite or configured PostgreSQL storage.

## Security
Do not commit .env, personal MCP URLs, API keys, raw resumes or conversation databases. The agent uses only MCP search tools.
