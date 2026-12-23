# NODARA — Backend

**See Beyond the Blockchain.**  
AI-Powered Blockchain Intelligence backend built with Python 3.11+ and FastAPI as a modular monolith targeting **Base Mainnet** (Chain ID `8453`).

## Prerequisites

- macOS (tested on Apple Silicon / 8 GB RAM)
- Python **3.11+**
- Shared virtual environment at the NODARA project root (`../.venv` relative to `backend/`)

## Installation

From the NODARA project root (`nodara/`), create `.venv` with Python 3.11+ (if not already created) and install backend dependencies:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e "./backend[dev]"
cp backend/.env.example backend/.env
```

If you are already inside `backend/`, activate the project-root virtual environment via `../.venv`:

```bash
cd backend
source ../.venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

## Environment Variables

Configure Base Mainnet RPC and indexed transfer settings in `backend/.env` (see `backend/.env.example`):

- `DEFAULT_NETWORK=base-mainnet`
- `DEFAULT_CHAIN_ID=8453`
- `BASE_RPC_URL=https://mainnet.base.org` (replaceable with Alchemy or another Base RPC provider URL)
- `RPC_TIMEOUT_SECONDS=10.0`
- `ALCHEMY_API_KEY=` (optional for Batches 1–2.2; required when querying indexed wallet transfers)
- `ALCHEMY_BASE_URL=https://base-mainnet.g.alchemy.com/v2`
- `ALCHEMY_TIMEOUT_SECONDS=15.0`
- `TRANSFER_CURSOR_SECRET=` (required when issuing or verifying HMAC-SHA256 signed pagination cursors)
- `DEFAULT_ACTIVITY_ANALYSIS_MAX_TRANSFERS=250` (default bounded transfer cap for wallet activity summaries)
- `MAX_ACTIVITY_ANALYSIS_TRANSFERS=1000` (hard upper bound for `max_transfers` on wallet activity summaries)
- `DATABASE_PATH=./data/nodara.db` (local SQLite persistence path for investigations, findings, summaries, and Q&A; use `:memory:` for ephemeral testing)
- `GEMINI_API_KEY=` (optional backend-only Gemini API credential; required only for `/investigations/{id}/summary` and `/investigations/{id}/ask`)
- `GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta`
- `GEMINI_MODEL=gemini-2.0-flash`
- `GEMINI_TIMEOUT_SECONDS=20.0`
- `GEMINI_MAX_OUTPUT_TOKENS=1024`
- `AI_MAX_REQUESTS_PER_INVESTIGATION=10` (per-investigation budget across summaries and Q&A)
- `AI_MAX_TOOL_CALLS_PER_REQUEST=4` (read-only tool call cap per AI request)
- `AI_MAX_QUESTION_LENGTH=1000`
- `AI_MAX_PROMPT_CHARS=24000`

## Running the Development Server

From `backend/` with the root virtual environment active:

```bash
cd backend
source ../.venv/bin/activate
uvicorn nodara.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive API docs (enabled in non-production environments):
- Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## Linting and Automated Tests

From `backend/` with the root virtual environment active:

```bash
cd backend
source ../.venv/bin/activate
python -m ruff check .
python -m pytest
```

## Endpoint Verification

### Service Health (`GET /api/v1/health`)

```bash
curl -s http://127.0.0.1:8000/api/v1/health | python3 -m json.tool
```

### Base Mainnet RPC Status (`GET /api/v1/network/status`)

```bash
curl -s http://127.0.0.1:8000/api/v1/network/status | python3 -m json.tool
```

### Wallet Overview (`GET /api/v1/wallets/{address}/overview`)

Retrieves EIP-55 checksummed address metadata and native ETH balance on Base Mainnet (Chain ID `8453`):

```bash
curl -s http://127.0.0.1:8000/api/v1/wallets/0xd8da6bf26964af9d7eed9e03e53415d37aa96045/overview | python3 -m json.tool
```

Expected response (`200 OK`):

```json
{
    "address": "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
    "network": "base-mainnet",
    "chain_id": 8453,
    "native_symbol": "ETH",
    "native_balance_eth": "1.25",
    "native_balance_wei": "1250000000000000000",
    "latest_block": 24890123,
    "provider": "web3-json-rpc",
    "timestamp": "2026-12-10T17:15:00Z"
}
```

### Indexed Wallet Transfers (`GET /api/v1/wallets/{address}/transfers`)

Retrieves normalized incoming and outgoing asset transfers (`external`, `internal`, `erc20`, `erc721`, `erc1155`) on Base Mainnet via Alchemy's `alchemy_getAssetTransfers` API with HMAC-SHA256 cursor pagination:

```bash
curl -s "http://127.0.0.1:8000/api/v1/wallets/0xd8da6bf26964af9d7eed9e03e53415d37aa96045/transfers?direction=both&categories=external,erc20&limit=25" | python3 -m json.tool
```

Query parameters:
- `direction`: `incoming`, `outgoing`, or `both` (default: `both`)
- `category` / `categories`: repeatable `?category=erc20` or comma-separated `?categories=external,erc20` (default: all 5 categories)
- `order`: `asc` or `desc` (default: `desc`)
- `limit`: integer between `1` and `100` (default: `25`)
- `cursor`: opaque HMAC-SHA256 signed pagination token returned in `next_cursor`
- `exclude_zero_value`: boolean (default: `true`)

### Deterministic Wallet Activity Summary (`GET /api/v1/wallets/{address}/activity-summary`)

Computes deterministic direction counts, category breakdowns, contract-isolated `Decimal` asset volume flows, NFT collection counts, UTC daily timeline buckets, and explicit truncation/coverage metadata across bounded wallet transfers on Base Mainnet:

```bash
curl -s "http://127.0.0.1:8000/api/v1/wallets/0xd8da6bf26964af9d7eed9e03e53415d37aa96045/activity-summary?direction=both&max_transfers=250" | python3 -m json.tool
```

Query parameters:
- `direction`: `incoming`, `outgoing`, or `both` (default: `both`)
- `category` / `categories`: repeatable `?category=erc20` or comma-separated `?categories=external,erc20` (default: all 5 categories)
- `from_block` / `to_block`: inclusive block bounds (integer, `0x`-hex, or `latest`)
- `order`: `asc` or `desc` (default: `desc`)
- `max_transfers`: positive integer up to `MAX_ACTIVITY_ANALYSIS_TRANSFERS` (default: `DEFAULT_ACTIVITY_ANALYSIS_MAX_TRANSFERS`)
- `exclude_zero_value`: boolean (default: `true`)

### Indicators-Only Wallet Risk Assessment (`GET /api/v1/wallets/{address}/risk-assessment`)

Evaluates the 7 approved Milestone 4 deterministic, evidence-backed risk indicators (ruleset `m4-indicators-1.0.0`) across bounded wallet transfers on Base Mainnet. Runs in `indicators_only` mode (`score`, `risk_level`, and `severity` are strictly `null`):

```bash
curl -s "http://127.0.0.1:8000/api/v1/wallets/0xd8da6bf26964af9d7eed9e03e53415d37aa96045/risk-assessment?direction=both&max_transfers=250" | python3 -m json.tool
```

Query parameters match `/activity-summary`:
- `direction`: `incoming`, `outgoing`, or `both` (default: `both`)
- `category` / `categories`: repeatable `?category=erc20` or comma-separated `?categories=external,erc20` (default: all 5 categories)
- `from_block` / `to_block`: inclusive block bounds (integer, `0x`-hex, or `latest`)
- `order`: `asc` or `desc` (default: `desc`)
- `max_transfers`: positive integer up to `MAX_ACTIVITY_ANALYSIS_TRANSFERS` (default: `DEFAULT_ACTIVITY_ANALYSIS_MAX_TRANSFERS`)
- `exclude_zero_value`: boolean (default: `true`)

### Persistent Wallet Investigations & Evidence-Grounded AI (Milestone 5)

Persists wallet investigations, deterministic Milestone 4 findings, AI summaries, and Q&A entries in SQLite (`DATABASE_PATH`) behind the modular `InvestigationRepository` interface, with cost-controlled Gemini AI access via `AIProvider`:

- `POST /api/v1/investigations` — create and run a persistent wallet investigation (collects overview, activity summary, and risk assessment snapshots + findings)
- `GET /api/v1/investigations` — list investigation history (`wallet_address`, `status`, `limit`, `offset`)
- `GET /api/v1/investigations/{investigation_id}` — retrieve full investigation detail, snapshots, findings, and latest summary
- `GET /api/v1/investigations/{investigation_id}/findings` — retrieve persisted deterministic findings
- `POST /api/v1/investigations/{investigation_id}/summary` — generate and persist a citation-checked AI summary
- `POST /api/v1/investigations/{investigation_id}/ask` — ask a natural-language question strictly grounded in investigation evidence

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/investigations \
  -H "Content-Type: application/json" \
  -d '{"wallet_address":"0xd8da6bf26964af9d7eed9e03e53415d37aa96045","title":"Initial review"}' | python3 -m json.tool
```
