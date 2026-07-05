"""Detection rules R1-R4 (detection_spec.md section 2). Pure SQL/Python,
no LLM. Each rule is (duckdb_conn) -> list[Finding]."""
import duckdb

from schema import Finding

FUNNEL_STEP_ORDER = [
    "signed_up", "created_workspace", "completed_setup",
    "connected_integration", "created_first_project",
]

# human-readable labels for titles -- never surface raw column/flag names
# in a Finding.title (the #1 "this is a prototype" tell in the demo UI)
STEP_LABELS = {
    "signed_up": "sign-up",
    "created_workspace": "workspace creation step",
    "completed_setup": "setup completion step",
    "connected_integration": "integration connection step",
    "created_first_project": "first project creation step",
}

FLAG_LABELS = {
    "invited_within_7d": "teammate invites",
    "has_automations_adopter": "automations adoption",
}

# One line to add a new behavioural flag to R2.
ACTIVATION_GAP_FLAGS = ["invited_within_7d"]

# One line to add a new feature-adoption flag to R3.
STICKY_FEATURE_FLAGS = ["has_automations_adopter"]


def r1_funnel_dropoff(con: duckdb.DuckDBPyConnection) -> list[Finding]:
    rows = con.sql("""
        select step_name, count(distinct user_id) as n
        from main_marts.fct_onboarding_funnel
        group by 1
    """).fetchall()
    counts = dict(rows)

    findings = []
    prev_step, prev_n = None, None
    for step in FUNNEL_STEP_ORDER:
        n = counts.get(step, 0)
        if prev_step is not None and prev_n:
            conversion = n / prev_n
            entering = prev_n
            if conversion < 0.5 and entering >= 200:
                findings.append(Finding(
                    finding_type="funnel_dropoff",
                    title=f"Onboarding drop-off: {STEP_LABELS.get(step, step)}",
                    metric_evidence={
                        "step_name": step,
                        "prev_step": prev_step,
                        "conversion_rate": conversion,
                        "entering_n": entering,
                        "converted_n": n,
                    },
                    affected_cohort={
                        "filter": f"reached_{prev_step} = true and reached_{step} = false",
                        "n": entering - n,
                    },
                    magnitude=1 - conversion,
                    sample_size=min(entering, n),
                    source_models=["fct_onboarding_funnel"],
                ))
        prev_step, prev_n = step, n
    return findings


def r2_activation_gap(con: duckdb.DuckDBPyConnection) -> list[Finding]:
    findings = []
    for flag in ACTIVATION_GAP_FLAGS:
        rows = con.sql(f"""
            select {flag} as flag_value, avg(activated::int) as rate, count(*) as n
            from main_marts.dim_users
            where {flag} is not null
            group by 1
        """).fetchall()
        by_flag = {flag_value: (rate, n) for flag_value, rate, n in rows}
        if True not in by_flag or False not in by_flag:
            continue
        rate_true, n_true = by_flag[True]
        rate_false, n_false = by_flag[False]
        gap = abs(rate_true - rate_false)
        if gap > 0.20 and n_true >= 100 and n_false >= 100:
            findings.append(Finding(
                finding_type="activation_gap",
                title=f"Activation cliff: {FLAG_LABELS.get(flag, flag)}",
                metric_evidence={
                    "flag": flag,
                    "activation_with_flag": rate_true,
                    "activation_without_flag": rate_false,
                },
                affected_cohort={"filter": f"{flag} = false", "n": n_false},
                magnitude=gap,
                sample_size=min(n_true, n_false),
                source_models=["dim_users"],
            ))
    return findings


def r3_sticky_feature(con: duckdb.DuckDBPyConnection) -> list[Finding]:
    findings = []
    for flag in STICKY_FEATURE_FLAGS:
        rows = con.sql(f"""
            select {flag} as flag_value,
                   avg(churned::int) as churn_rate,
                   avg(expanded::int) as expansion_rate,
                   count(*) as n
            from main_marts.dim_accounts
            group by 1
        """).fetchall()
        by_flag = {flag_value: (churn, exp, n) for flag_value, churn, exp, n in rows}
        if True not in by_flag or False not in by_flag:
            continue
        churn_true, exp_true, n_true = by_flag[True]
        churn_false, exp_false, n_false = by_flag[False]
        churn_gap = abs(churn_true - churn_false)
        expansion_gap = abs(exp_true - exp_false)
        expansion_ratio = (exp_true / exp_false) if exp_false > 0 else float("inf")
        if n_true < 30 or n_false < 30:
            continue
        if churn_gap > 0.08 or expansion_ratio > 1.5:
            findings.append(Finding(
                finding_type="sticky_feature",
                title=f"Hidden sticky feature: {FLAG_LABELS.get(flag, flag)}",
                metric_evidence={
                    "flag": flag,
                    "churn_with_adopter": churn_true,
                    "churn_without_adopter": churn_false,
                    "expansion_with_adopter": exp_true,
                    "expansion_without_adopter": exp_false,
                },
                affected_cohort={"filter": f"{flag} = false", "n": n_false},
                # raw 0-1 outcome gap, commensurable with R1/R2/R4 -- no
                # rule-specific normalisation constant (see spec section 3)
                magnitude=max(churn_gap, expansion_gap),
                sample_size=min(n_true, n_false),
                source_models=["dim_accounts"],
                caveats=["correlational — adoption may reflect account health rather than cause it"],
            ))
    return findings


def r4_expansion_signal(con: duckdb.DuckDBPyConnection) -> list[Finding]:
    rows = con.sql("""
        with ranked as (
            select
                account_id,
                month,
                utilisation,
                row_number() over (partition by account_id order by month desc) as months_ago
            from main_marts.fct_monthly_account_health
        ),
        last_two as (
            select account_id
            from ranked
            where months_ago in (1, 2) and utilisation > 0.8
            group by account_id
            having count(*) = 2
        ),
        recent_expansion as (
            select distinct account_id
            from main_staging.stg_subscription_events
            where event_type = 'expansion'
              and event_date >= (select max(event_date) from main_staging.stg_subscription_events) - interval 60 day
        )
        select l.account_id, r.utilisation
        from last_two l
        join ranked r on r.account_id = l.account_id and r.months_ago = 1
        where l.account_id not in (select account_id from recent_expansion)
    """).fetchall()

    if not rows:
        return []

    # sorted so finding_id (hashed from affected_cohort) is stable across
    # re-runs regardless of the query's row-return order
    account_ids = sorted(r[0] for r in rows)
    mean_utilisation = sum(r[1] for r in rows) / len(rows)
    return [Finding(
        finding_type="expansion_signal",
        title="Expansion signal: sustained high seat utilisation",
        metric_evidence={
            "mean_utilisation": mean_utilisation,
            "qualifying_accounts": len(account_ids),
        },
        affected_cohort={
            "filter": "utilisation > 0.8 for 2 most recent consecutive months, no expansion in last 60 days",
            "account_ids": account_ids,
            "n": len(account_ids),
        },
        magnitude=mean_utilisation,
        sample_size=len(account_ids),
        source_models=["fct_monthly_account_health"],
    )]


ALL_RULES = [r1_funnel_dropoff, r2_activation_gap, r3_sticky_feature, r4_expansion_signal]


def run_all(con: duckdb.DuckDBPyConnection) -> list[Finding]:
    findings = []
    for rule in ALL_RULES:
        findings.extend(rule(con))
    return findings
