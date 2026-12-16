# NODARA — Batch 2.4 Changes & Integration Guide

## Summary

Batch 2.4 implements **Deterministic Wallet Activity Intelligence** (`GET /api/v1/wallets/{address}/activity-summary`) on top of Batches 1–2.3, adding bounded paginated transfer retrieval via `WalletTransferService`, exact `Decimal` per-asset volume breakdowns (`AssetVolumeSummary`) keyed by canonical contract address/asset identity, separated ERC-721/ERC-1155 collection counts (`NftActivitySummary`), UTC timeline/daily activity aggregation (`TimelineSummary`), and explicit completeness/truncation coverage metadata (`AnalysisCoverage`).

---

## Added Files (Relative to `backend/`)

- `src/nodara/intelligence/__init__.py`: Package exports for `WalletActivityService` and `compute_wallet_activity`.
- `src/nodara/intelligence/activity.py`: Pure deterministic analytics engine (`compute_wallet_activity`) computing direction totals, category breakdowns, contract-isolated `Decimal` fungible/native flows, NFT collection counts, and UTC daily activity buckets.
- `src/nodara/intelligence/service.py`: `WalletActivityService` orchestrating bounded cursor pagination through `WalletTransferService` with configurable `max_transfers` enforcement and coverage reporting.
- `src/nodara/schemas/intelligence.py`: Pydantic v2 schemas (`ActivityTotals`, `CategoryActivitySummary`, `AssetVolumeSummary`, `NftActivitySummary`, `DailyActivityBucket`, `TimelineSummary`, `AnalysisCoverage`, `WalletActivitySummaryResponse`) with exact non-scientific `Decimal` serialization.
- `tests/test_wallet_activity.py`: Unit tests for empty datasets, exact `Decimal` arithmetic, contract-address isolation for same-symbol ERC-20 tokens, missing contract address isolation, NFT separation, and UTC timestamp normalization/deduplication.
- `tests/test_wallet_activity_service.py`: Async unit tests for single-page and multi-page traversal, filter propagation, `max_transfers` truncation metadata, broken cursor detection, and provider error propagation.
- `tests/test_wallet_activity_api.py`: API integration tests for `GET /api/v1/wallets/{address}/activity-summary`, coverage reporting, validation/error envelopes, and Batch 2.3 backwards compatibility.

## Modified Files (Relative to `backend/`)

- `CHANGES.md`: Documented Batch 2.4 additions, modifications, and verification steps.
- `README.md`: Documented `DEFAULT_ACTIVITY_ANALYSIS_MAX_TRANSFERS`, `MAX_ACTIVITY_ANALYSIS_TRANSFERS`, and `GET /api/v1/wallets/{address}/activity-summary`.
- `src/nodara/core/config.py`: Added `default_activity_analysis_max_transfers` (default `250`) and `max_activity_analysis_transfers` (default `1000`) with bounds validation.
- `src/nodara/api/dependencies.py`: Added `get_wallet_activity_service` (`WalletActivityServiceDep`).
- `src/nodara/api/v1/wallets.py`: Added `GET /api/v1/wallets/{address}/activity-summary` while preserving `GET /api/v1/wallets/{address}/overview`, `GET /api/v1/wallets/{address}/transfers`, and `GET /api/v1/wallets/{address}/transactions`.

## Removed Files

- None.

---

## Integration & Verification Instructions

1. Extract `NODARA_Batch_2.4_FINAL.zip` into your `nodara/` workspace so `backend/` aligns with your repository layout:
   ```bash
   unzip -o /path/to/NODARA_Batch_2.4_FINAL.zip -d .
   ```
2. Activate the shared virtual environment in the NODARA project root (`../.venv`):
   ```bash
   cd backend
   source ../.venv/bin/activate
   ```
3. Run Ruff and Pytest from `backend/`:
   ```bash
   python -m ruff check .
   python -m ruff format --check .
   python -m pytest
   ```
