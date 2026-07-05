"""CLI entrypoint: detect -> rank -> recommend -> persist (detection_spec.md
section 7).

Usage: python engine/run_detection.py [--no-llm]
  --no-llm  stop after rank (acceptance test / offline use, no API calls)
"""
import os
import sys

import duckdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rules import run_all
from ranking import rank
from persist import get_connection, init_tables, upsert_finding, seed_demo_experiments

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dbt", "flywheel.duckdb")


def print_finding(i, f):
    print(f"{i}. [{f.finding_type}] {f.title}")
    print(f"   magnitude={f.magnitude:.3f}  sample_size={f.sample_size}  finding_id={f.finding_id}")
    print(f"   metric_evidence: {f.metric_evidence}")
    print(f"   affected_cohort: { {k: v for k, v in f.affected_cohort.items() if k != 'account_ids'} }")
    if f.caveats:
        print(f"   caveats: {f.caveats}")


def main():
    no_llm = "--no-llm" in sys.argv

    con = duckdb.connect(DB_PATH, read_only=no_llm)
    findings = rank(run_all(con))
    con.close()

    if not findings:
        print("No findings surfaced.")
        return

    if no_llm:
        for i, f in enumerate(findings, 1):
            print_finding(i, f)
            print()
        return

    from ranking import priority
    from recommend import recommend

    pcon = get_connection()
    init_tables(pcon)

    for i, f in enumerate(findings, 1):
        print_finding(i, f)
        result = recommend(f)
        upsert_finding(pcon, f, priority(f), result["status"], result["output"])
        if result["status"] == "ok":
            out = result["output"]
            print(f"   diagnosis: {out['diagnosis']}")
            print(f"   recommendation: {out['recommendation']}")
            print(f"   scores: {out['scores']}")
            print(f"   experiment_brief: {out['experiment_brief']}")
            if result["ungrounded_numbers"]:
                print(f"   ⚠ UNGROUNDED NUMBERS (not in metric_evidence): {result['ungrounded_numbers']}")
        else:
            print(f"   ⚠ recommendation FAILED: {result.get('error')}")
        print()

    seed_demo_experiments(pcon, [f.finding_id for f in findings])
    pcon.close()


if __name__ == "__main__":
    main()
