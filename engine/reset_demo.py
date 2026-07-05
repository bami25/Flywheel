"""Idempotent demo reset. Run this before every demo for a pristine state:
clears experiments + findings, re-runs detect -> rank -> recommend, and
re-seeds the fixed 3-experiment demo arc.

Usage: python engine/reset_demo.py
"""
import json
import os
import sys

import duckdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rules import run_all
from ranking import rank, priority
from recommend import recommend
from persist import init_tables, upsert_finding, seed_demo_experiments

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dbt", "flywheel.duckdb")


def main():
    con = duckdb.connect(DB_PATH)
    init_tables(con)

    # finding_id is a stable hash of (finding_type, cohort) -- reuse any
    # already-computed llm_output for the same finding rather than
    # re-spending an LLM call on unchanged demo data. recommendation_status
    # is not reused: it doubles as the UI dismiss flag, so a prior dismiss
    # must never carry into the reset findings.
    cached_llm_output = {
        row[0]: row[1]
        for row in con.sql("select finding_id, llm_output from findings where llm_output is not null").fetchall()
    }

    con.execute("delete from experiments")
    con.execute("delete from findings")

    findings = rank(run_all(con))
    if len(findings) != 4:
        raise RuntimeError(f"expected 4 planted findings, detected {len(findings)}")

    for f in findings:
        if f.finding_id in cached_llm_output:
            status, output = "ok", json.loads(cached_llm_output[f.finding_id])
        else:
            result = recommend(f)
            status, output = result["status"], result["output"]
        upsert_finding(con, f, priority(f), status, output)

    # the #1-ranked finding stays unlinked so its Approve button shows in the
    # demo; the other 3 get the fixed proposed / approved / completed arc.
    seed_demo_experiments(con, [f.finding_id for f in findings[1:4]])

    total = con.sql("select count(*) from findings").fetchone()[0]
    dismissed = con.sql("select count(*) from findings where recommendation_status = 'dismissed'").fetchone()[0]
    live = con.sql("select count(*) from experiments where status in ('approved', 'running')").fetchone()[0]

    print(f"Demo reset complete: {total} findings ({dismissed} dismissed), {live} experiment(s) live.")
    for i, f in enumerate(findings, 1):
        print(f"  #{i} [{f.finding_type}] {f.title}")

    con.close()


if __name__ == "__main__":
    main()
