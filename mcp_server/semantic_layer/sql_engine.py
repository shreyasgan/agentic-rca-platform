"""Governed Semantic Layer over SQLite for financial & Chase Card metrics."""

from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, List, Tuple

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|PRAGMA|VACUUM|EXEC)\b",
    re.IGNORECASE,
)

APPROVED_TABLES = {"card_metrics", "lob_financials"}

CANONICAL_METRICS: Dict[str, Dict[str, str]] = {
    "net_charge_off_rate": {
        "table": "card_metrics",
        "expression": "ROUND(AVG(net_charge_off_rate_pct), 2)",
        "description": "Annualized net charge-off rate (%) for Chase Card Services.",
        "approved_filters": "quarter, product, segment",
    },
    "spend_volume_bn": {
        "table": "card_metrics",
        "expression": "ROUND(SUM(spend_volume_bn), 2)",
        "description": "Total cardholder purchase volume in USD billions.",
        "approved_filters": "quarter, product, segment",
    },
    "delinquency_30d_pct": {
        "table": "card_metrics",
        "expression": "ROUND(AVG(delinquency_30d_pct), 2)",
        "description": "30+ day delinquency rate (%) across active card accounts.",
        "approved_filters": "quarter, product, segment",
    },
    "revenue_bn": {
        "table": "lob_financials",
        "expression": "ROUND(SUM(revenue_bn), 2)",
        "description": "Managed net revenue in USD billions by Line of Business.",
        "approved_filters": "quarter, lob",
    },
    "roe_pct": {
        "table": "lob_financials",
        "expression": "ROUND(AVG(roe_pct), 2)",
        "description": "Return on Equity (%) by Line of Business.",
        "approved_filters": "quarter, lob",
    },
    "nim_bps": {
        "table": "lob_financials",
        "expression": "ROUND(AVG(nim_bps), 1)",
        "description": "Net Interest Margin in basis points.",
        "approved_filters": "quarter, lob",
    },
}


class SQLValidationError(ValueError):
    """Raised when a SQL query violates semantic-layer governance rules."""


class GovernedSemanticLayer:
    """In-memory SQLite semantic layer with canonical metrics and SQL validation."""

    def __init__(self) -> None:
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._seed_data()

    def _seed_data(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE card_metrics (
                quarter TEXT NOT NULL,
                product TEXT NOT NULL,
                segment TEXT NOT NULL,
                spend_volume_bn REAL NOT NULL,
                net_charge_off_rate_pct REAL NOT NULL,
                delinquency_30d_pct REAL NOT NULL,
                active_accounts_m REAL NOT NULL
            );

            CREATE TABLE lob_financials (
                quarter TEXT NOT NULL,
                lob TEXT NOT NULL,
                revenue_bn REAL NOT NULL,
                net_income_bn REAL NOT NULL,
                roe_pct REAL NOT NULL,
                nim_bps REAL NOT NULL,
                aum_trillion REAL NOT NULL
            );
            """
        )
        card_rows = [
            ("2025Q3", "Sapphire Reserve", "Affluent", 42.6, 1.82, 1.15, 4.8),
            ("2025Q3", "Freedom Unlimited", "Core", 61.4, 3.45, 2.38, 19.2),
            ("2025Q3", "Ink Business", "Small Business", 38.9, 2.21, 1.49, 6.1),
            ("2025Q4", "Sapphire Reserve", "Affluent", 47.8, 1.91, 1.21, 5.0),
            ("2025Q4", "Freedom Unlimited", "Core", 66.2, 3.68, 2.55, 19.6),
            ("2025Q4", "Ink Business", "Small Business", 41.5, 2.34, 1.58, 6.3),
            ("2026Q1", "Sapphire Reserve", "Affluent", 45.2, 1.88, 1.19, 5.1),
            ("2026Q1", "Freedom Unlimited", "Core", 63.1, 3.52, 2.44, 19.8),
            ("2026Q1", "Ink Business", "Small Business", 40.3, 2.28, 1.52, 6.4),
        ]
        self._conn.executemany(
            "INSERT INTO card_metrics VALUES (?, ?, ?, ?, ?, ?, ?)", card_rows
        )

        lob_rows = [
            ("2025Q3", "CCB", 17.8, 4.3, 31.2, 268.0, 0.0),
            ("2025Q3", "AWM", 5.4, 1.4, 34.5, 142.0, 3.9),
            ("2025Q3", "CIB", 17.1, 5.6, 16.8, 118.0, 0.0),
            ("2025Q4", "CCB", 18.6, 4.5, 32.4, 271.0, 0.0),
            ("2025Q4", "AWM", 5.8, 1.6, 36.1, 145.0, 4.1),
            ("2025Q4", "CIB", 17.9, 6.1, 17.9, 121.0, 0.0),
            ("2026Q1", "CCB", 18.2, 4.4, 31.8, 269.5, 0.0),
            ("2026Q1", "AWM", 6.1, 1.7, 37.0, 148.0, 4.3),
            ("2026Q1", "CIB", 18.4, 6.3, 18.4, 123.0, 0.0),
        ]
        self._conn.executemany(
            "INSERT INTO lob_financials VALUES (?, ?, ?, ?, ?, ?, ?)", lob_rows
        )
        self._conn.commit()

    def list_canonical_metrics(self) -> Dict[str, Dict[str, str]]:
        return CANONICAL_METRICS

    def validate_sql(self, sql: str) -> Tuple[bool, str]:
        cleaned = sql.strip()
        if not cleaned:
            return False, "SQL query is empty."
        if ";" in cleaned.rstrip(";"):
            return False, "Multiple SQL statements are not allowed."
        if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
            return False, "Only read-only SELECT/WITH queries are permitted."
        if FORBIDDEN_SQL_PATTERN.search(cleaned):
            return False, "Forbidden DDL/DML keyword detected."
        # Verify referenced tables are approved
        tables = re.findall(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", cleaned, re.IGNORECASE)
        if not tables:
            return False, "Query must reference at least one approved table."
        unapproved = [t for t in tables if t.lower() not in APPROVED_TABLES]
        if unapproved:
            return False, f"Unapproved table(s) referenced: {unapproved}."
        return True, "OK"

    def execute_query(self, sql: str) -> Dict[str, Any]:
        ok, reason = self.validate_sql(sql)
        if not ok:
            raise SQLValidationError(reason)
        cursor = self._conn.execute(sql.rstrip(";"))
        rows = [dict(r) for r in cursor.fetchall()]
        return {
            "source_id": "sql:governed_semantic_layer",
            "sql": sql.strip(),
            "row_count": len(rows),
            "rows": rows,
        }
