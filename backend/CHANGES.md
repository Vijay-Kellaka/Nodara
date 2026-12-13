# NODARA — Batch 2.3 Changes & Integration Guide

## Summary

Batch 2.3 implements Base Mainnet Indexed Wallet Transfer History (`GET /api/v1/wallets/{address}/transfers`, plus hidden compatibility alias `GET /api/v1/wallets/{address}/transactions`), adding an asynchronous `AlchemyTransferProvider` built on `alchemy_getAssetTransfers`, exact `Decimal` normalization across `external`, `internal`, `erc20`, `erc721`, and `erc1155` transfers, wallet-relative direction classification (`incoming`, `outgoing`, `self`), dual-stream deduplication with HMAC-SHA256 signed stateless pagination cursors, and unit/integration tests.

---

## Added Files (Relative to `backend/`)

- `src/nodara/blockchain/alchemy.py`: `AlchemyTransferProvider` implementing `IndexedTransferProvider` over Alchemy JSON-RPC (`alchemy_getAssetTransfers`) with strict JSON-RPC `2.0` and request/response `id` envelope validation, HTTPX `AsyncClient`, `Decimal` JSON float parsing, rate-limit/timeout mapping, and secret-safe logging/representation.
- `src/nodara/blockchain/transfers.py`: Transfer normalization (`normalize_raw_transfer`), direction classification (`classify_transfer_direction`), HMAC-SHA256 signed cursor codec (`TransferCursorCodec` persisting stream cursors, frontier block bounds, carry-over items, and seen IDs), and `WalletTransferService`.
- `src/nodara/schemas/transfers.py`: Pydantic v2 schemas (`TransferCategory`, `TransferDirectionFilter`, `TransferDirection`, `SortOrder`, `AssetTransferQuery`, `RawAssetTransferPage`, `Erc1155TokenTransfer`, `TransferMetadata`, `NormalizedTransfer`, `WalletTransfersResponse`).
- `tests/test_alchemy_client.py`: Unit tests for `AlchemyTransferProvider` RPC payload construction, validation, error/timeout/429 handling, secret redaction, and HTTPX client lifecycle ownership.
- `tests/test_transfer_service.py`: Unit tests for direction classification, exact `Decimal` ERC-20/721/1155 normalization, HMAC cursor tampering/binding checks, and combined incoming/outgoing stream pagination.
- `tests/test_wallet_transactions_api.py`: API integration, validation, error envelope, and independent RPC/indexed provider shutdown lifecycle tests.

## Modified Files (Relative to `backend/`)

- `CHANGES.md`: Documented Batch 2.3 changes, added/modified files, and integration instructions.
- `README.md`: Documented Batch 2.3 environment variables (`ALCHEMY_API_KEY`, `ALCHEMY_BASE_URL`, `ALCHEMY_TIMEOUT_SECONDS`, `TRANSFER_CURSOR_SECRET`) and `GET /api/v1/wallets/{address}/transfers`.
- `src/nodara/core/config.py`: Added `alchemy_api_key`, `alchemy_base_url`, `alchemy_timeout_seconds`, and `transfer_cursor_secret` settings with safe host/presence properties.
- `src/nodara/core/exceptions.py`: Added `InvalidTransferFilterError` (`400`), `InvalidCursorError` (`400`), `CursorQueryMismatchError` (`400`), `IndexedTransferProviderError` (`503`), `TransferOrderingResolutionError` (`503`), and `UpstreamRateLimitError` (`429`).
- `src/nodara/core/logging.py`: Added `cursor` and URL `/v2/<key>` / query-param redaction patterns.
- `src/nodara/blockchain/base.py`: Added `IndexedTransferProvider` abstract base class alongside `RPCProvider`.
- `src/nodara/blockchain/__init__.py`: Exported `AlchemyTransferProvider`, `IndexedTransferProvider`, `TransferCursorCodec`, `WalletTransferService`, `classify_transfer_direction`, and `normalize_raw_transfer`.
- `src/nodara/api/dependencies.py`: Added `get_indexed_transfer_provider` (`IndexedTransferProviderDep`) and `get_wallet_transfer_service` (`WalletTransferServiceDep`).
- `src/nodara/api/v1/wallets.py`: Added `GET /api/v1/wallets/{address}/transfers` (and hidden alias `GET /api/v1/wallets/{address}/transactions`).
- `src/nodara/main.py`: Wired `indexed_provider` into `create_app` and `lifespan` with independent shutdown cleanup.

## Removed Files

- None.

---

## Integration Instructions

1. Extract this ZIP archive into your `nodara/` workspace so `backend/` aligns with your existing directory layout:
   ```bash
   unzip -o /path/to/NODARA_Batch_2.3_Implementation.zip -d .
   ```
2. Configure `ALCHEMY_API_KEY` and `TRANSFER_CURSOR_SECRET` in `backend/.env`.
3. Activate the shared virtual environment in the NODARA project root (`../.venv`):
   ```bash
   cd backend
   source ../.venv/bin/activate
   ```
4. Run Ruff and Pytest from `backend/` to verify linting and the full test suite:
   ```bash
   python -m ruff check .
   python -m pytest
   ```
