
# NODARA — Master Technical Blueprint

Tagline: See Beyond the Blockchain.
Product: AI-Powered Blockchain Intelligence

## 1. PRODUCT OBJECTIVE

Transform raw blockchain activity into connected,
explainable and verifiable intelligence.

Initial target: Base Mainnet.

Architecture: Modular monolith, designed for
future multi-chain expansion.

## 2. TECHNOLOGY STACK

Frontend:
- Next.js
- React
- TypeScript
- Tailwind CSS

Backend:
- Python 3.11+
- FastAPI
- Pydantic
- SQLAlchemy

Data:
- PostgreSQL
- DuckDB for analytical workloads
- NetworkX for graph analysis

Blockchain:
- Base Mainnet
- Web3.py
- RPC provider abstraction
- Indexed blockchain data provider abstraction

AI:
- Gemini API
- Tool-based investigation
- Structured outputs
- Evidence-grounded responses

Testing:
- Pytest
- Vitest
- Playwright

## 3. DATABASE DESIGN

Core entities:

Wallet:
- id
- address
- network
- first_seen
- last_analyzed

Transaction:
- hash
- block_number
- from_address
- to_address
- value
- timestamp
- status

Investigation:
- id
- wallet_address
- status
- created_at
- completed_at

Finding:
- id
- investigation_id
- finding_type
- severity
- explanation
- evidence_reference

WalletRelationship:
- source_wallet
- destination_wallet
- relationship_type
- transaction_count

Report:
- id
- investigation_id
- report_data
- created_at

ProviderSync:
- provider
- network
- last_synced_block
- sync_status

Use database migrations and appropriate indexes.
Avoid duplicating blockchain source-of-truth data.

## 4. API DESIGN

Initial endpoints:

GET /api/v1/health

GET /api/v1/wallets/{address}/overview

GET /api/v1/wallets/{address}/transactions

POST /api/v1/investigations

GET /api/v1/investigations/{id}

GET /api/v1/investigations/{id}/findings

GET /api/v1/investigations/{id}/graph

POST /api/v1/investigations/{id}/ask

GET /api/v1/investigations/{id}/report

Use request validation, pagination, error handling
and versioned APIs.

## 5. BLOCKCHAIN DATA PIPELINE

1. Accept and validate wallet address.
2. Retrieve wallet information.
3. Retrieve indexed transaction history.
4. Fetch additional on-chain details when needed.
5. Normalize transaction data.
6. Store relevant investigation data.
7. Pass normalized data to intelligence modules.
8. Generate structured findings.

Important:
RPC and indexed-data providers are separate
integration interfaces.

Do not assume a basic RPC endpoint can return
complete historical wallet transaction lists.

## 6. INTELLIGENCE ENGINE

Modules:

- Wallet profiling
- Transaction behavior analysis
- Counterparty analysis
- Transaction frequency analysis
- Value-flow analysis
- Suspicious-pattern indicators
- Wallet relationship discovery

Risk assessment:
- Deterministic scoring
- Explainable indicators
- Evidence references
- Confidence and data coverage
- No unsupported accusations

A risk score is an analytical signal,
not proof of malicious activity.

## 7. AI INVESTIGATION ENGINE

Gemini responsibilities:

- Interpret structured findings.
- Answer investigation questions.
- Summarize wallet behavior.
- Explain risk indicators.
- Generate investigation reports.

AI restrictions:

- Never invent transaction details.
- Never fabricate wallet relationships.
- Never independently determine blockchain facts.
- Use retrieved evidence only.
- Clearly identify missing information.
- Distinguish facts from hypotheses.

AI tools must be read-only initially.

## 8. FRONTEND MODULES

- Dashboard
- Wallet investigation
- Transaction explorer
- Risk analysis
- Intelligence graph
- AI investigation workspace
- Investigation reports
- Settings

## 9. SECURITY

- Store secrets in environment variables.
- Never expose API credentials in frontend code.
- Validate all external inputs.
- Implement rate limiting.
- Apply strict API timeouts.
- Protect against prompt injection.
- Never collect wallet private keys.
- Do not execute autonomous transactions.

## 10. DEVELOPMENT PRIORITIES

Milestone 1:
Working backend and health endpoint.

Milestone 2:
Base blockchain connectivity.

Milestone 3:
Wallet overview and transaction retrieval.

Milestone 4:
Transaction intelligence and risk indicators.

Milestone 5:
Gemini investigation integration.

Milestone 6:
Frontend dashboard and wallet investigation.

Milestone 7:
Graph visualization and reports.

Milestone 8:
Testing, security and deployment.

## 11. ENGINEERING PRINCIPLES

- Modular and maintainable code.
- Type safety and data validation.
- Automated testing.
- Structured logging.
- Evidence-backed results.
- Provider-independent integrations.
- Cost-conscious infrastructure.
- No unnecessary complexity.
- Document important architectural decisions.
