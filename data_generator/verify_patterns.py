"""
Flywheel — pattern verification harness
Checks each planted insight is actually discoverable in the generated CSVs.
This doubles as the reference logic for the detection engine later.
Run after generate_data.py:  python3 verify_patterns.py
"""
import os
import pandas as pd

SEEDS = os.path.join(os.path.dirname(__file__), "..", "seeds")

events = pd.read_csv(os.path.join(SEEDS, "events.csv"), parse_dates=["event_ts"])
users = pd.read_csv(os.path.join(SEEDS, "users.csv"), parse_dates=["signup_date"])
accounts = pd.read_csv(os.path.join(SEEDS, "accounts.csv"))
subs = pd.read_csv(os.path.join(SEEDS, "subscription_events.csv"), parse_dates=["event_date"])

# Activation definition (same one the dbt model will use):
# created_first_project within 14 days of signup
first_project = (events[events.event_name == "created_first_project"]
                 .groupby("user_id").event_ts.min().rename("first_project_ts"))
u = users.merge(first_project, on="user_id", how="left")
u["activated"] = (u.first_project_ts - u.signup_date).dt.days <= 14

# Invite within 7 days of signup
invites = (events[events.event_name == "invited_teammate"]
           .groupby("user_id").event_ts.min().rename("invite_ts"))
u = u.merge(invites, on="user_id", how="left")
u["invited_7d"] = (u.invite_ts - u.signup_date).dt.days <= 7

print("=" * 62)
print("P1  ACTIVATION CLIFF (invite within 7 days)")
seg = u.groupby(u.invited_7d.fillna(False)).activated.agg(["mean", "count"])
for flag, row in seg.iterrows():
    label = "invited teammate <=7d" if flag else "no invite <=7d      "
    print(f"    {label}: activation {row['mean']:.1%}  (n={int(row['count']):,})")

print("=" * 62)
print("P2  HIDDEN STICKY FEATURE (automations)")
auto_users = set(events[(events.event_name == "used_feature") &
                        (events.feature == "automations")].user_id)
share_activated = u[u.activated.fillna(False)].user_id.isin(auto_users).mean()
print(f"    adoption among activated users: {share_activated:.1%}")
auto_accounts = set(events[events.user_id.isin(auto_users)].account_id)
acc = accounts.copy()
acc["has_automations"] = acc.account_id.isin(auto_accounts)
churn = acc.groupby("has_automations").churned.mean()
print(f"    churn — accounts WITH adopter:    {churn.get(True, float('nan')):.1%}")
print(f"    churn — accounts WITHOUT adopter: {churn.get(False, float('nan')):.1%}")
exp_accounts = set(subs[subs.event_type == "expansion"].account_id)
acc["expanded"] = acc.account_id.isin(exp_accounts)
exp = acc.groupby("has_automations").expanded.mean()
print(f"    expansion — WITH adopter: {exp.get(True, float('nan')):.1%}   WITHOUT: {exp.get(False, float('nan')):.1%}")

print("=" * 62)
print("P3  EXPANSION SIGNAL (seat utilisation)")
n_exp = (subs.event_type == "expansion").sum()
print(f"    expansion events in dataset: {n_exp} across {len(exp_accounts)} accounts")

print("=" * 62)
print("P4  ONBOARDING FUNNEL")
funnel_steps = ["signed_up", "created_workspace", "completed_setup",
                "connected_integration", "created_first_project"]
counts = {s: events[events.event_name == s].user_id.nunique() for s in funnel_steps}
prev = None
for s in funnel_steps:
    conv = f"  ({counts[s]/prev:.0%} of prev)" if prev else ""
    print(f"    {s:<24}{counts[s]:>6,}{conv}")
    prev = counts[s]

print("=" * 62)
print("HEADLINE NUMBERS")
print(f"    accounts: {len(accounts):,}   users: {len(users):,}   events: {len(events):,}")
print(f"    overall activation rate: {u.activated.fillna(False).mean():.1%}")
print(f"    account churn rate (12mo): {acc.churned.mean():.1%}")
