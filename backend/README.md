# NODARA — Backend Foundation

**See Beyond the Blockchain.**  
AI-Powered Blockchain Intelligence backend built with Python 3.11+ and FastAPI as a modular monolith targeting **Base Mainnet**.

## Prerequisites

- macOS (tested on Apple Silicon / 8 GB RAM)
- Python **3.11.18**
- Virtual environment at `backend/.venv`

## Installation

From the `nodara/backend` directory, verify Python 3.11 is available, create `.venv` explicitly with `python3.11`, and install dependencies:

```bash
cd backend
python3.11 --version
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
cp .env.example .env
```

## Running the Development Server

```bash
source .venv/bin/activate
uvicorn nodara.main:app --reload --host 127.0.0.1 --port 8000
```

Interactive API docs (enabled in non-production environments):
- Swagger UI: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## Linting and Automated Tests

```bash
source .venv/bin/activate
ruff check .
pytest
```

## Health Check Verification

```bash
curl -s http://127.0.0.1:8000/api/v1/health | python3.11 -m json.tool
```

Expected response (`200 OK`):

```json
{
    "status": "ok",
    "service": "NODARA",
    "version": "0.1.0",
    "environment": "development",
    "network": {
        "name": "base-mainnet",
        "chain_id": 8453
    },
    "timestamp": "2026-12-10T10:30:00Z"
}
```
