"""
Flywheel — dbt mart validation harness
Re-checks the four planted patterns (P1-P4) against the dbt/DuckDB marts and
compares them to data_generator/verify_patterns.py's reference numbers
computed directly from the raw CSVs. Run after `dbt build`:

    python3 validate_marts.py
"""
import os
import duckdb

DB_PATH = os.path.join(os.path.dirname(__file__), "flywheel.duckdb")
con = duckdb.connect(DB_PATH, read_only=True)


def pct(x):
    return f"{x:.1%}" if x is not None else "n/a"


print("=" * 62)
print("P1  ACTIVATION CLIFF (dim_users)")
rows = con.sql("""
    select invited_within_7d, avg(activated::int) as rate, count(*) as n
    from main_marts.dim_users
    group by 1
""").fetchall()
for invited, rate, n in rows:
    label = "invited teammate <=7d" if invited else "no invite <=7d      "
    print(f"    {label}: activation {pct(rate)}  (n={n:,})")

print("=" * 62)
print("P2  HIDDEN STICKY FEATURE (dim_users / dim_accounts)")
adoption = con.sql("""
    select avg(uses_automations::int)
    from main_marts.dim_users where activated
""").fetchone()[0]
print(f"    adoption among activated users: {pct(adoption)}")
churn = con.sql("""
    select has_automations_adopter, avg(churned::int) as churn_rate
    from main_marts.dim_accounts group by 1
""").fetchall()
churn_map = dict(churn)
print(f"    churn — accounts WITH adopter:    {pct(churn_map.get(True))}")
print(f"    churn — accounts WITHOUT adopter: {pct(churn_map.get(False))}")
exp = con.sql("""
    select has_automations_adopter, avg(expanded::int) as exp_rate
    from main_marts.dim_accounts group by 1
""").fetchall()
exp_map = dict(exp)
print(f"    expansion — WITH adopter: {pct(exp_map.get(True))}   WITHOUT: {pct(exp_map.get(False))}")

print("=" * 62)
print("P3  EXPANSION SIGNAL (fct_monthly_account_health)")
n_exp, n_exp_accounts = con.sql("""
    select count(*), count(distinct account_id) from main_marts.dim_accounts where expanded
""").fetchone()
print(f"    accounts that ever expanded: {n_exp_accounts}")
n_qualified = con.sql("""
    select count(distinct account_id) from main_marts.fct_monthly_account_health
    where is_expansion_qualified
""").fetchone()[0]
print(f"    accounts ever expansion-qualified (event-derived MAU >0.8 util, 2 consecutive months): {n_qualified}")

print("=" * 62)
print("P4  ONBOARDING FUNNEL (fct_onboarding_funnel)")
funnel = con.sql("""
    select step_name, step_order, count(distinct user_id) as n
    from main_marts.fct_onboarding_funnel
    group by 1, 2 order by 2
""").fetchall()
prev = None
for step, order, n in funnel:
    conv = f"  ({n/prev:.0%} of prev)" if prev else ""
    print(f"    {step:<24}{n:>6,}{conv}")
    prev = n

print("=" * 62)
print("HEADLINE NUMBERS")
accounts, users = con.sql("""
    select (select count(*) from main_marts.dim_accounts),
           (select count(*) from main_marts.dim_users)
""").fetchone()
overall_activation = con.sql("select avg(activated::int) from main_marts.dim_users").fetchone()[0]
churn_rate = con.sql("select avg(churned::int) from main_marts.dim_accounts").fetchone()[0]
print(f"    accounts: {accounts:,}   users: {users:,}")
print(f"    overall activation rate: {pct(overall_activation)}")
print(f"    account churn rate (12mo): {pct(churn_rate)}")

con.close()
