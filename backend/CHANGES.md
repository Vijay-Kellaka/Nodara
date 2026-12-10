# NODARA — Batch 2.1 Changes & Integration Guide

## Summary

Batch 2.1 implements Base Mainnet JSON-RPC integration using a replaceable `RPCProvider` abstraction backed by `Web3.py` (`AsyncWeb3` + `AsyncHTTPProvider`), strict timeout and chain ID (`8453`) verification, sanitized logging/error handling, official `AsyncHTTPProvider.disconnect()` lifecycle cleanup, and the `GET /api/v1/network/status` endpoint.

---

## Added Files (Relative to `backend/`)

- `CHANGES.md`: Release manifest and step-by-step integration instructions for Batch 2.1.
- `src/nodara/blockchain/__init__.py`: Package exports for `RPCProvider`, `Web3RPCProvider`, and `NetworkStatusService`.
- `src/nodara/blockchain/base.py`: Abstract `RPCProvider` interface with async context manager support and `close()` lifecycle hook.
- `src/nodara/blockchain/rpc.py`: `Web3RPCProvider` asynchronous Web3.py implementation with `asyncio.wait_for` timeout protection, payload validation, secret-safe host-only logging, and idempotent `AsyncHTTPProvider.disconnect()` cleanup.
- `src/nodara/blockchain/service.py`: `NetworkStatusService` verifying chain ID `8453` and retrieving the latest Base Mainnet block height.
- `src/nodara/schemas/network.py`: `NetworkStatusResponse` Pydantic v2 response schema.
- `src/nodara/api/v1/network.py`: `GET /api/v1/network/status` FastAPI route handler.
- `tests/test_rpc_provider.py`: Offline unit tests for `Web3RPCProvider` (connectivity, genesis block `0`, timeouts, `Web3Exception` masking, transport failures, malformed payloads, secret URL redaction, and idempotent/concurrent `close()`).
- `tests/test_network_status.py`: Offline integration tests for `GET /api/v1/network/status` (connected `200`, `X-Request-ID` preservation, chain ID mismatch `502`, RPC failure `503`, and lifespan shutdown cleanup).

## Modified Files (Relative to `backend/`)

- `pyproject.toml`: Added `web3>=7.7.0,<8.0.0` to `[project.dependencies]`.
- `.env.example`: Added `BASE_RPC_URL=https://mainnet.base.org` and `RPC_TIMEOUT_SECONDS=10.0`.
- `README.md`: Documented Base Mainnet RPC environment variables, root-level `../.venv` activation, and `GET /api/v1/network/status` verification.
- `src/nodara/main.py`: Initialized application-scoped `RPCProvider` in `create_app()` and closed it cleanly in `lifespan` shutdown.
- `src/nodara/core/config.py`: Added `base_rpc_url`, `rpc_timeout_seconds`, HTTP(S) URL validation, and `base_rpc_host` secret-safe hostname property.
- `src/nodara/core/exceptions.py`: Added `BlockchainConnectionError` (`503`, `BLOCKCHAIN_UNAVAILABLE`) and `ChainMismatchError` (`502`, `CHAIN_ID_MISMATCH`).
- `src/nodara/api/dependencies.py`: Added `get_rpc_provider` (`RPCProviderDep`) and `get_network_status_service` (`NetworkStatusServiceDep`).
- `src/nodara/api/v1/router.py`: Registered `network.router` under `/api/v1`.
- `tests/test_config.py`: Retained all Batch 1 configuration tests and added unit tests for `BASE_RPC_URL` validation, `base_rpc_host` credential/key stripping, and `RPC_TIMEOUT_SECONDS` bounds.

## Removed Files

- None.

---

## Integration Instructions

1. Extract this ZIP archive directly into your `nodara/backend/` directory so paths align with `pyproject.toml`, `.env.example`, `src/nodara/...`, and `tests/...`:
   ```bash
   cd backend
   unzip -o /path/to/nodara-base-rpc-batch-2.1-corrected.zip -d .
   ```
2. Activate the virtual environment located in the NODARA project root (`../.venv`) and install the updated `web3` dependency:
   ```bash
   source ../.venv/bin/activate
   pip install -e ".[dev]"
   ```
3. Ensure your local `backend/.env` includes the Base Mainnet RPC settings from `backend/.env.example`:
   ```env
   BASE_RPC_URL=https://mainnet.base.org
   RPC_TIMEOUT_SECONDS=10.0
   ```
4. Run Ruff and Pytest from `backend/` to verify linting and automated tests:
   ```bash
   python -m ruff check .
   python -m pytest
   ```
