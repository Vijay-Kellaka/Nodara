"""SQLite implementation of InvestigationRepository with versioned migrations."""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nodara.db.repository import InvestigationRepository
from nodara.schemas.investigations import (
    AIUsageMetrics,
    InvestigationDetailResponse,
    InvestigationFindingRecord,
    InvestigationRecord,
    InvestigationStatus,
    InvestigationSummaryResponse,
)

# Ordered, idempotent schema migrations applied inside transactions.
_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS investigations (
            id TEXT PRIMARY KEY,
            wallet_address TEXT NOT NULL,
            network TEXT NOT NULL,
            chain_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            title TEXT,
            notes TEXT,
            wallet_snapshot_json TEXT,
            activity_snapshot_json TEXT,
            risk_snapshot_json TEXT,
            coverage_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_investigations_wallet
            ON investigations (wallet_address, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_investigations_status
            ON investigations (status, created_at DESC);

        CREATE TABLE IF NOT EXISTS investigation_findings (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            rule_id TEXT NOT NULL,
            finding_type TEXT NOT NULL,
            status TEXT NOT NULL,
            severity TEXT,
            summary TEXT NOT NULL,
            explanation TEXT NOT NULL,
            observed_metrics_json TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            caveats_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (investigation_id) REFERENCES investigations (id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_findings_investigation
            ON investigation_findings (investigation_id, rule_id);

        CREATE TABLE IF NOT EXISTS investigation_summaries (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            summary_text TEXT NOT NULL,
            observed_evidence_json TEXT NOT NULL,
            ai_interpretation_json TEXT NOT NULL,
            evidence_references_json TEXT NOT NULL,
            limitations_json TEXT NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (investigation_id) REFERENCES investigations (id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_summaries_investigation
            ON investigation_summaries (investigation_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS investigation_qa (
            id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            observed_evidence_json TEXT NOT NULL,
            ai_interpretation_json TEXT NOT NULL,
            evidence_references_json TEXT NOT NULL,
            limitations_json TEXT NOT NULL,
            tool_calls_used INTEGER NOT NULL DEFAULT 0,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_tokens INTEGER NOT NULL DEFAULT 0,
            completion_tokens INTEGER NOT NULL DEFAULT 0,
            total_tokens INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (investigation_id) REFERENCES investigations (id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_qa_investigation
            ON investigation_qa (investigation_id, created_at ASC);
        """,
    ),
)


def _dump_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _load_json(raw: str | None) -> Any:
    if raw is None:
        return None
    return json.loads(raw)


def _format_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    ts = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return ts.isoformat()


def _parse_dt(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    parsed = datetime.fromisoformat(raw)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


class SQLiteInvestigationRepository(InvestigationRepository):
    """Thread-safe local SQLite repository with WAL mode and schema migrations."""

    def __init__(self, database_path: str) -> None:
        self._database_path = database_path
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    def _connect(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn

        if self._database_path != ":memory:":
            db_file = Path(self._database_path)
            db_file.parent.mkdir(parents=True, exist_ok=True)

        conn = sqlite3.connect(
            self._database_path,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        if self._database_path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
        self._conn = conn
        return conn

    def initialize(self) -> None:
        """Apply pending versioned schema migrations idempotently."""
        with self._lock:
            conn = self._connect()
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                )
                """
            )
            applied_rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            applied_versions = {int(row["version"]) for row in applied_rows}
            now_iso = _format_dt(datetime.now(UTC))

            for version, script in _MIGRATIONS:
                if version in applied_versions:
                    continue
                conn.executescript(script)
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, now_iso),
                )
            conn.commit()

    def close(self) -> None:
        """Close the SQLite connection if open."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.initialize()
        assert self._conn is not None
        return self._conn

    def create_investigation(
        self,
        *,
        investigation_id: str,
        wallet_address: str,
        network: str,
        chain_id: int,
        status: InvestigationStatus,
        title: str | None,
        notes: str | None,
        created_at: datetime,
    ) -> None:
        ts_str = _format_dt(created_at)
        with self._lock:
            conn = self._require_conn()
            conn.execute(
                """
                INSERT INTO investigations (
                    id, wallet_address, network, chain_id, status, title, notes,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    investigation_id,
                    wallet_address,
                    network,
                    chain_id,
                    status.value,
                    title,
                    notes,
                    ts_str,
                    ts_str,
                ),
            )
            conn.commit()

    def update_investigation(
        self,
        *,
        investigation_id: str,
        status: InvestigationStatus,
        wallet_overview: dict[str, Any] | None = None,
        activity_summary: dict[str, Any] | None = None,
        risk_assessment: dict[str, Any] | None = None,
        coverage: dict[str, Any] | None = None,
        updated_at: datetime,
        completed_at: datetime | None = None,
    ) -> None:
        with self._lock:
            conn = self._require_conn()
            conn.execute(
                """
                UPDATE investigations
                SET status = ?,
                    wallet_snapshot_json = ?,
                    activity_snapshot_json = ?,
                    risk_snapshot_json = ?,
                    coverage_json = ?,
                    updated_at = ?,
                    completed_at = ?
                WHERE id = ?
                """,
                (
                    status.value,
                    _dump_json(wallet_overview) if wallet_overview is not None else None,
                    _dump_json(activity_summary) if activity_summary is not None else None,
                    _dump_json(risk_assessment) if risk_assessment is not None else None,
                    _dump_json(coverage) if coverage is not None else None,
                    _format_dt(updated_at),
                    _format_dt(completed_at),
                    investigation_id,
                ),
            )
            conn.commit()

    def save_findings(
        self,
        *,
        investigation_id: str,
        findings: list[InvestigationFindingRecord],
    ) -> None:
        with self._lock:
            conn = self._require_conn()
            conn.execute(
                "DELETE FROM investigation_findings WHERE investigation_id = ?",
                (investigation_id,),
            )
            conn.executemany(
                """
                INSERT INTO investigation_findings (
                    id, investigation_id, rule_id, finding_type, status, severity,
                    summary, explanation, observed_metrics_json, evidence_json,
                    caveats_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        item.id,
                        item.investigation_id,
                        item.rule_id,
                        item.finding_type,
                        item.status,
                        item.severity,
                        item.summary,
                        item.explanation,
                        _dump_json(item.observed_metrics),
                        _dump_json(item.evidence_references),
                        _dump_json(item.caveats),
                        _format_dt(item.created_at),
                    )
                    for item in findings
                ],
            )
            conn.commit()

    def list_findings(self, investigation_id: str) -> list[InvestigationFindingRecord]:
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                """
                SELECT id, investigation_id, rule_id, finding_type, status, severity,
                       summary, explanation, observed_metrics_json, evidence_json,
                       caveats_json, created_at
                FROM investigation_findings
                WHERE investigation_id = ?
                ORDER BY rule_id ASC
                """,
                (investigation_id,),
            ).fetchall()

        return [
            InvestigationFindingRecord(
                id=row["id"],
                investigation_id=row["investigation_id"],
                rule_id=row["rule_id"],
                finding_type=row["finding_type"],
                status=row["status"],
                severity=None,
                summary=row["summary"],
                explanation=row["explanation"],
                observed_metrics=_load_json(row["observed_metrics_json"]) or {},
                evidence_references=_load_json(row["evidence_json"]) or [],
                caveats=_load_json(row["caveats_json"]) or [],
                created_at=_parse_dt(row["created_at"]) or datetime.now(UTC),
            )
            for row in rows
        ]

    def _count_ai_requests_unlocked(self, conn: sqlite3.Connection, investigation_id: str) -> int:
        summary_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM investigation_summaries WHERE investigation_id = ?",
            (investigation_id,),
        ).fetchone()["cnt"]
        qa_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM investigation_qa WHERE investigation_id = ?",
            (investigation_id,),
        ).fetchone()["cnt"]
        return int(summary_count) + int(qa_count)

    def count_ai_requests(self, investigation_id: str) -> int:
        with self._lock:
            conn = self._require_conn()
            return self._count_ai_requests_unlocked(conn, investigation_id)

    def investigation_exists(self, investigation_id: str) -> bool:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT 1 FROM investigations WHERE id = ?",
                (investigation_id,),
            ).fetchone()
            return row is not None

    def list_investigations(
        self,
        *,
        limit: int,
        offset: int,
        wallet_address: str | None = None,
        status: InvestigationStatus | None = None,
    ) -> tuple[list[InvestigationRecord], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if wallet_address is not None:
            clauses.append("wallet_address = ?")
            params.append(wallet_address)
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            conn = self._require_conn()
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) AS cnt FROM investigations {where_sql}",
                    params,
                ).fetchone()["cnt"]
            )
            rows = conn.execute(
                f"""
                SELECT id, wallet_address, network, chain_id, status, title, notes,
                       created_at, updated_at, completed_at
                FROM investigations
                {where_sql}
                ORDER BY created_at DESC, id ASC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

            items: list[InvestigationRecord] = []
            for row in rows:
                inv_id = row["id"]
                finding_count = int(
                    conn.execute(
                        "SELECT COUNT(*) AS cnt FROM investigation_findings "
                        "WHERE investigation_id = ?",
                        (inv_id,),
                    ).fetchone()["cnt"]
                )
                ai_used = self._count_ai_requests_unlocked(conn, inv_id)
                items.append(
                    InvestigationRecord(
                        id=inv_id,
                        wallet_address=row["wallet_address"],
                        network=row["network"],
                        chain_id=int(row["chain_id"]),
                        status=InvestigationStatus(row["status"]),
                        title=row["title"],
                        notes=row["notes"],
                        finding_count=finding_count,
                        ai_requests_used=ai_used,
                        created_at=_parse_dt(row["created_at"]) or datetime.now(UTC),
                        updated_at=_parse_dt(row["updated_at"]) or datetime.now(UTC),
                        completed_at=_parse_dt(row["completed_at"]),
                    )
                )
        return items, total

    def get_investigation(
        self,
        investigation_id: str,
        *,
        ai_requests_limit: int,
    ) -> InvestigationDetailResponse | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                """
                SELECT id, wallet_address, network, chain_id, status, title, notes,
                       wallet_snapshot_json, activity_snapshot_json, risk_snapshot_json,
                       coverage_json, created_at, updated_at, completed_at
                FROM investigations
                WHERE id = ?
                """,
                (investigation_id,),
            ).fetchone()
            if row is None:
                return None

            summary_row = conn.execute(
                """
                SELECT id, investigation_id, summary_text, observed_evidence_json,
                       ai_interpretation_json, evidence_references_json, limitations_json,
                       provider, model, prompt_tokens, completion_tokens, total_tokens,
                       created_at
                FROM investigation_summaries
                WHERE investigation_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """,
                (investigation_id,),
            ).fetchone()

            qa_count = int(
                conn.execute(
                    "SELECT COUNT(*) AS cnt FROM investigation_qa WHERE investigation_id = ?",
                    (investigation_id,),
                ).fetchone()["cnt"]
            )
            ai_used = self._count_ai_requests_unlocked(conn, investigation_id)

        findings = self.list_findings(investigation_id)
        latest_summary: InvestigationSummaryResponse | None = None
        if summary_row is not None:
            latest_summary = InvestigationSummaryResponse(
                id=summary_row["id"],
                investigation_id=summary_row["investigation_id"],
                summary=summary_row["summary_text"],
                observed_evidence=_load_json(summary_row["observed_evidence_json"]) or [],
                ai_interpretation=_load_json(summary_row["ai_interpretation_json"]) or [],
                evidence_references=_load_json(summary_row["evidence_references_json"]) or [],
                limitations=_load_json(summary_row["limitations_json"]) or [],
                provider=summary_row["provider"],
                model=summary_row["model"],
                usage=AIUsageMetrics(
                    prompt_tokens=int(summary_row["prompt_tokens"]),
                    completion_tokens=int(summary_row["completion_tokens"]),
                    total_tokens=int(summary_row["total_tokens"]),
                ),
                ai_requests_used=max(ai_used, 1),
                ai_requests_limit=ai_requests_limit,
                created_at=_parse_dt(summary_row["created_at"]) or datetime.now(UTC),
            )

        return InvestigationDetailResponse(
            id=row["id"],
            wallet_address=row["wallet_address"],
            network=row["network"],
            chain_id=int(row["chain_id"]),
            status=InvestigationStatus(row["status"]),
            title=row["title"],
            notes=row["notes"],
            wallet_overview=_load_json(row["wallet_snapshot_json"]),
            activity_summary=_load_json(row["activity_snapshot_json"]),
            risk_assessment=_load_json(row["risk_snapshot_json"]),
            coverage=_load_json(row["coverage_json"]),
            findings=findings,
            latest_summary=latest_summary,
            qa_count=qa_count,
            ai_requests_used=ai_used,
            ai_requests_limit=ai_requests_limit,
            created_at=_parse_dt(row["created_at"]) or datetime.now(UTC),
            updated_at=_parse_dt(row["updated_at"]) or datetime.now(UTC),
            completed_at=_parse_dt(row["completed_at"]),
        )

    def save_summary(
        self,
        *,
        summary_id: str,
        investigation_id: str,
        summary: str,
        observed_evidence: list[str],
        ai_interpretation: list[str],
        evidence_references: list[str],
        limitations: list[str],
        provider: str,
        model: str,
        usage: AIUsageMetrics,
        created_at: datetime,
        ai_requests_limit: int,
    ) -> InvestigationSummaryResponse:
        with self._lock:
            conn = self._require_conn()
            conn.execute(
                """
                INSERT INTO investigation_summaries (
                    id, investigation_id, summary_text, observed_evidence_json,
                    ai_interpretation_json, evidence_references_json, limitations_json,
                    provider, model, prompt_tokens, completion_tokens, total_tokens,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    summary_id,
                    investigation_id,
                    summary,
                    _dump_json(observed_evidence),
                    _dump_json(ai_interpretation),
                    _dump_json(evidence_references),
                    _dump_json(limitations),
                    provider,
                    model,
                    usage.prompt_tokens,
                    usage.completion_tokens,
                    usage.total_tokens,
                    _format_dt(created_at),
                ),
            )
            conn.execute(
                "UPDATE investigations SET updated_at = ? WHERE id = ?",
                (_format_dt(created_at), investigation_id),
            )
            conn.commit()
            ai_used = self._count_ai_requests_unlocked(conn, investigation_id)

        return InvestigationSummaryResponse(
            id=summary_id,
            investigation_id=investigation_id,
            summary=summary,
            observed_evidence=observed_evidence,
            ai_interpretation=ai_interpretation,
            evidence_references=evidence_references,
            limitations=limitations,
            provider=provider,
            model=model,
            usage=usage,
            ai_requests_used=ai_used,
            ai_requests_limit=ai_requests_limit,
            created_at=created_at,
        )

    def save_qa_entry(
        self,
        *,
        qa_id: str,
        investigation_id: str,
        question: str,
        answer: str,
        observed_evidence: list[str],
        ai_interpretation: list[str],
        evidence_references: list[str],
        limitations: list[str],
        tool_calls_used: int,
        provider: str,
        model: str,
        usage: AIUsageMetrics,
        created_at: datetime,
    ) -> None:
        with self._lock:
            conn = self._require_conn()
            conn.execute(
                """
                INSERT INTO investigation_qa (
                    id, investigation_id, question, answer, observed_evidence_json,
                    ai_interpretation_json, evidence_references_json, limitations_json,
                    tool_calls_used, provider, model, prompt_tokens, completion_tokens,
                    total_tokens, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    qa_id,
                    investigation_id,
                    question,
                    answer,
                    _dump_json(observed_evidence),
                    _dump_json(ai_interpretation),
                    _dump_json(evidence_references),
                    _dump_json(limitations),
                    tool_calls_used,
                    provider,
                    model,
                    usage.prompt_tokens,
                    usage.completion_tokens,
                    usage.total_tokens,
                    _format_dt(created_at),
                ),
            )
            conn.execute(
                "UPDATE investigations SET updated_at = ? WHERE id = ?",
                (_format_dt(created_at), investigation_id),
            )
            conn.commit()

    def list_qa_entries(
        self,
        investigation_id: str,
        *,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                """
                SELECT id, question, answer, observed_evidence_json,
                       ai_interpretation_json, evidence_references_json, limitations_json,
                       tool_calls_used, provider, model, created_at
                FROM investigation_qa
                WHERE investigation_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (investigation_id, limit),
            ).fetchall()

        return [
            {
                "id": row["id"],
                "question": row["question"],
                "answer": row["answer"],
                "observed_evidence": _load_json(row["observed_evidence_json"]) or [],
                "ai_interpretation": _load_json(row["ai_interpretation_json"]) or [],
                "evidence_references": _load_json(row["evidence_references_json"]) or [],
                "limitations": _load_json(row["limitations_json"]) or [],
                "tool_calls_used": int(row["tool_calls_used"]),
                "provider": row["provider"],
                "model": row["model"],
                "created_at": row["created_at"],
            }
            for row in reversed(rows)
        ]
