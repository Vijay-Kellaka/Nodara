# NODARA — Backend

**See Beyond the Blockchain.**  
AI-Powered Blockchain Intelligence backend built with Python 3.11+ and FastAPI as a modular monolith targeting **Base Mainnet**.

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

Configure Base Mainnet RPC settings in `backend/.env` (see `backend/.env.example`):

- `DEFAULT_NETWORK=base-mainnet`
- `DEFAULT_CHAIN_ID=8453`
- `BASE_RPC_URL=https://mainnet.base.org` (replaceable with Alchemy or another Base RPC provider URL)
- `RPC_TIMEOUT_SECONDS=10.0`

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
