# T1: credentials in the obsolete AI-service copy

Scope: `E:\DAO\cyber-chain-work\api-ai-server\` (obsolete, unversioned) and `api-ai-server.zip` (byte-identical archive of it; 46 files compared).
Values were never printed. Each was compared with the current configuration by SHA-256 only, and URL parts (user, password, host, database) were compared separately.

## Credential files found

| File | In folder | In zip | Notes |
|---|---|---|---|
| `.env` | yes | yes (identical, all value hashes equal) | live values, see below |
| `.env.example` | yes | yes | placeholders |
| `.venv/.../certifi/cacert.pem` (zip only) | n/a | yes | public CA bundle, not a secret |

## Variables in the obsolete `.env` and where the same value is used today

| Variable (name only) | Same value currently used in | Risk |
|---|---|---|
| `RAG_DEV_TOKEN` | `dao-platform/.env` → `AI_SERVER_TOKEN`; `api-ai-server1/api-ai-server/.env` → `RAG_DEV_TOKEN` and `DAO_BACKEND_TOKEN` | **High.** This is the live shared server token between the backend and the AI service, also present in the obsolete folder and zip. |
| `POSTGRES_URL` | No identical URL. Same host and same database; different user and password. | **High if that role still exists.** Probably the role in use before the C5 hardening (runtime role separation). |
| `OLLAMA_BASE_URL` | both current `.env` files | none (local endpoint, not a secret) |
| `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL` | current AI `.env` (and dao `.env` for the embed model) | none |

Rotation, disabling the old database role and deleting the obsolete copy are human actions, listed in `../PENDING_HUMAN.md` (P1).
