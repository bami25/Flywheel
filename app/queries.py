"""Read/write access to dbt/flywheel.duckdb for the Streamlit app.
Read-only against the dbt marts; writes only to experiments and
findings.recommendation_status."""
import json
import os
from datetime import datetime

import duckdb
import streamlit as st

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dbt", "flywheel.duckdb")


@st.cache_resource
def get_connection() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(DB_PATH, read_only=False)


@st.cache_data(ttl=60)
def get_scan_stats(_con: duckdb.DuckDBPyConnection) -> dict:
    accounts = _con.sql("select count(*) from main_marts.dim_accounts").fetchone()[0]
    events = _con.sql("select count(*) from main_staging.stg_events").fetchone()[0]
    opportunities = _con.sql(
        "select count(*) from findings where recommendation_status != 'dismissed'"
    ).fetchone()[0]
    experiments_live = _con.sql(
        "select count(*) from experiments where status in ('approved', 'running')"
    ).fetchone()[0]
    last_scan = _con.sql("select max(detected_at) from findings").fetchone()[0]
    return {
        "accounts": accounts,
        "events": events,
        "opportunities": opportunities,
        "experiments_live": experiments_live,
        "last_scan": last_scan,
    }


@st.cache_data(ttl=60)
def get_findings(_con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = _con.sql("""
        select finding_id, finding_type, title, metric_evidence, affected_cohort,
               magnitude, sample_size, source_models, caveats, detected_at,
               priority, recommendation_status, llm_output
        from findings
        where recommendation_status != 'dismissed'
        order by priority desc
    """).fetchall()
    cols = ["finding_id", "finding_type", "title", "metric_evidence", "affected_cohort",
            "magnitude", "sample_size", "source_models", "caveats", "detected_at",
            "priority", "recommendation_status", "llm_output"]
    findings = []
    for row in rows:
        d = dict(zip(cols, row))
        d["metric_evidence"] = json.loads(d["metric_evidence"]) if d["metric_evidence"] else {}
        d["affected_cohort"] = json.loads(d["affected_cohort"]) if d["affected_cohort"] else {}
        d["source_models"] = json.loads(d["source_models"]) if d["source_models"] else []
        d["caveats"] = json.loads(d["caveats"]) if d["caveats"] else []
        d["llm_output"] = json.loads(d["llm_output"]) if d["llm_output"] else None
        findings.append(d)
    return findings


@st.cache_data(ttl=60)
def get_experiments(_con: duckdb.DuckDBPyConnection) -> list[dict]:
    rows = _con.sql("""
        select e.experiment_id, e.finding_id, e.status, e.approved_at,
               e.outcome_notes, e.observed_lift, f.title, f.finding_type
        from experiments e
        join findings f on f.finding_id = e.finding_id
        order by
            case e.status
                when 'running' then 0
                when 'approved' then 1
                when 'proposed' then 2
                else 3
            end,
            e.approved_at desc nulls last
    """).fetchall()
    cols = ["experiment_id", "finding_id", "status", "approved_at",
            "outcome_notes", "observed_lift", "title", "finding_type"]
    return [dict(zip(cols, row)) for row in rows]


def approve_experiment(con: duckdb.DuckDBPyConnection, finding_id: str) -> None:
    """One experiment per finding -- stable id keyed off finding_id, upsert
    on repeat clicks (idempotent). A completed experiment is never
    downgraded back to approved."""
    experiment_id = f"exp_{finding_id[:12]}"
    now = datetime.now()
    con.execute(
        """
        insert into experiments (experiment_id, finding_id, status, approved_at)
        values (?, ?, 'approved', ?)
        on conflict (experiment_id) do update set
            status = case when experiments.status = 'completed' then experiments.status else 'approved' end,
            approved_at = case when experiments.status = 'completed' then experiments.approved_at else excluded.approved_at end
        """,
        [experiment_id, finding_id, now],
    )


def dismiss_finding(con: duckdb.DuckDBPyConnection, finding_id: str) -> None:
    con.execute(
        "update findings set recommendation_status = 'dismissed' where finding_id = ?",
        [finding_id],
    )
