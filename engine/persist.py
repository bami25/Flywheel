"""Persistence layer v0 (detection_spec.md section 5). Two DuckDB tables the
Streamlit app reads/writes: findings (every Finding + LLM output + priority)
and experiments (created when a user approves a brief)."""
import json
import os

import duckdb

from schema import Finding

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dbt", "flywheel.duckdb")


def get_connection() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(DB_PATH)


def init_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("""
        create table if not exists findings (
            finding_id            varchar primary key,
            finding_type          varchar,
            title                 varchar,
            metric_evidence       json,
            affected_cohort       json,
            magnitude             double,
            sample_size           integer,
            source_models         json,
            caveats               json,
            detected_at           timestamp,
            priority              double,
            recommendation_status varchar,
            llm_output            json
        )
    """)
    con.execute("""
        create table if not exists experiments (
            experiment_id  varchar primary key,
            finding_id     varchar references findings(finding_id),
            status         varchar,
            approved_at    timestamp,
            outcome_notes  varchar,
            observed_lift  double
        )
    """)


def upsert_finding(
    con: duckdb.DuckDBPyConnection,
    finding: Finding,
    priority: float,
    recommendation_status: str,
    llm_output: dict | None,
) -> None:
    con.execute(
        """
        insert or replace into findings
        (finding_id, finding_type, title, metric_evidence, affected_cohort,
         magnitude, sample_size, source_models, caveats, detected_at,
         priority, recommendation_status, llm_output)
        values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            finding.finding_id, finding.finding_type, finding.title,
            json.dumps(finding.metric_evidence, default=str),
            json.dumps(finding.affected_cohort, default=str),
            finding.magnitude, finding.sample_size,
            json.dumps(finding.source_models), json.dumps(finding.caveats),
            finding.detected_at, priority, recommendation_status,
            json.dumps(llm_output) if llm_output is not None else None,
        ],
    )


def seed_demo_experiments(con: duckdb.DuckDBPyConnection, finding_ids: list[str]) -> None:
    """Seed 2-3 completed experiment rows for demo credibility (section 5)."""
    demo_rows = [
        ("proposed", None, None, None),
        ("approved", "2026-05-01 00:00:00", None, None),
        ("completed", "2026-04-01 00:00:00",
         "Ran 4 weeks; invite nudge lifted 7-day invite rate as hypothesized.", 0.18),
    ]
    for (finding_id, (status, approved_at, notes, lift)) in zip(finding_ids, demo_rows):
        con.execute(
            """
            insert or replace into experiments
            (experiment_id, finding_id, status, approved_at, outcome_notes, observed_lift)
            values (?, ?, ?, ?, ?, ?)
            """,
            [f"exp_{finding_id[:12]}", finding_id, status, approved_at, notes, lift],
        )
