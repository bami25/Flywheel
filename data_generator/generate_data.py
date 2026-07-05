"""
Flywheel — Synthetic B2B SaaS dataset generator
================================================
Generates a believable 12-month world for a fictional B2B SaaS product
("Relay", a team workflow tool) with growth insights deliberately planted
so the detection engine has real, discoverable patterns to find.

Planted patterns (the demo insights):
  P1  ACTIVATION CLIFF   — users who invite a teammate within 7 days activate
                           at ~60%; users who don't activate at ~12%.
  P2  HIDDEN STICKY FEATURE — only ~18% of activated users adopt 'automations',
                           but accounts with >=1 adopter churn far less and
                           expand far more.
  P3  EXPANSION SIGNAL   — accounts with seat utilisation > 80% for 2
                           consecutive months are likely to expand within 60 days.
  P4  ONBOARDING DROP    — 'connected_integration' step has ~65% abandonment.

Outputs (CSV, into ../seeds/):
  accounts.csv, users.csv, events.csv, subscription_events.csv, support_tickets.csv

Everything is driven by CONFIG below — tweak and re-run. Seeded for
reproducibility.
"""

import csv
import os
import uuid
import numpy as np
from datetime import datetime, timedelta

CONFIG = {
    "seed": 42,
    "n_accounts": 300,
    "sim_start": datetime(2025, 7, 1),
    "sim_end": datetime(2026, 6, 30),
    # Segment mix and sizing
    "segments": {
        "SMB":        {"share": 0.60, "seats": (5, 15),   "plan": "starter", "price_per_seat": 12},
        "Mid-Market": {"share": 0.30, "seats": (15, 60),  "plan": "growth",  "price_per_seat": 25},
        "Enterprise": {"share": 0.10, "seats": (60, 200), "plan": "scale",   "price_per_seat": 45},
    },
    "channels": ["organic", "paid_social", "outbound", "referral", "content"],
    "channel_weights": [0.30, 0.25, 0.15, 0.15, 0.15],
    # Onboarding funnel step-through probabilities
    "funnel": {
        "created_workspace":     {"admin": 0.95, "member": 0.90},
        "completed_setup":       {"admin": 0.80, "member": 0.72},
        "connected_integration": {"admin": 0.35, "member": 0.30},  # P4: planted drop-off
    },
    # P1: activation cliff
    "invite_propensity": {"admin": 0.45, "member": 0.15},
    "activation_rate_with_invite": 0.61,
    "activation_rate_without_invite": 0.12,
    # P2: hidden sticky feature
    "automations_adoption_rate": 0.18,      # among activated users
    "monthly_churn_hazard_base": 0.045,     # account-level
    "churn_hazard_with_automations": 0.012,
    "churn_hazard_low_activation_multiplier": 1.8,  # if <25% of users activated
    # P3: expansion signal
    "utilisation_threshold": 0.80,
    "expansion_prob_after_signal": 0.50,
    "expansion_seat_uplift": (0.15, 0.40),  # % increase in seats
    "baseline_monthly_expansion_prob": 0.02,
    # Support
    "monthly_ticket_rate": {"SMB": 0.4, "Mid-Market": 1.2, "Enterprise": 3.0},
}

CORE_EVENTS = ["created_task", "commented", "completed_project",
               "viewed_dashboard", "shared_doc", "updated_status"]
TICKET_THEMES = ["billing", "permissions", "integration_error",
                 "performance", "how_to", "data_export"]

rng = np.random.default_rng(CONFIG["seed"])


def _id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def rand_dt_between(start, end):
    delta = (end - start).total_seconds()
    return start + timedelta(seconds=float(rng.uniform(0, delta)))


def month_starts(start, end):
    months, cur = [], datetime(start.year, start.month, 1)
    while cur <= end:
        months.append(cur)
        cur = datetime(cur.year + (cur.month == 12), (cur.month % 12) + 1, 1)
    return months


def pick_segment():
    names = list(CONFIG["segments"].keys())
    shares = [CONFIG["segments"][n]["share"] for n in names]
    return str(rng.choice(names, p=shares))


def generate():
    accounts, users, events, sub_events, tickets = [], [], [], [], []
    sim_start, sim_end = CONFIG["sim_start"], CONFIG["sim_end"]

    # Growth-weighted signup dates: more accounts sign up later in the year
    signup_weights = np.linspace(0.6, 1.4, 365)
    signup_weights /= signup_weights.sum()
    day_offsets = rng.choice(365, size=CONFIG["n_accounts"], p=signup_weights)

    for i in range(CONFIG["n_accounts"]):
        seg_name = pick_segment()
        seg = CONFIG["segments"][seg_name]
        account_id = _id("acc")
        acc_signup = sim_start + timedelta(days=int(day_offsets[i]))
        seats = int(rng.integers(seg["seats"][0], seg["seats"][1] + 1))
        channel = str(rng.choice(CONFIG["channels"], p=CONFIG["channel_weights"]))
        mrr = seats * seg["price_per_seat"]

        accounts.append({
            "account_id": account_id, "account_name": f"Company {i+1:03d}",
            "segment": seg_name, "acquisition_channel": channel,
            "signup_date": acc_signup.date().isoformat(),
            "initial_plan": seg["plan"], "initial_seats": seats,
            "initial_mrr": mrr,
        })
        sub_events.append({
            "subscription_event_id": _id("sub"), "account_id": account_id,
            "event_type": "new_business", "event_date": acc_signup.date().isoformat(),
            "mrr_delta": mrr, "mrr_after": mrr, "seats_after": seats, "plan": seg["plan"],
        })

        # ------------------------------------------------------------------
        # Users: 40-100% of seats provisioned — some accounts run hot on seats
        n_users = max(2, int(seats * rng.uniform(0.40, 1.00)))
        account_users = []
        automations_adopter_on_account = False
        activated_count = 0

        for u in range(n_users):
            role = "admin" if u == 0 else ("admin" if rng.random() < 0.1 else "member")
            u_signup = acc_signup if u == 0 else acc_signup + timedelta(
                days=float(rng.exponential(14)))
            if u_signup > sim_end:
                continue
            user_id = _id("usr")

            def emit(name, dt, feature=None):
                if dt <= sim_end:
                    events.append({
                        "event_id": _id("evt"), "user_id": user_id,
                        "account_id": account_id, "event_name": name,
                        "feature": feature or "", "event_ts": dt.isoformat(timespec="seconds"),
                    })

            emit("signed_up", u_signup)

            # Onboarding funnel (P4 planted at connected_integration)
            t = u_signup
            reached = True
            for step, probs in CONFIG["funnel"].items():
                if reached and rng.random() < probs[role if role in probs else "member"]:
                    t = t + timedelta(hours=float(rng.exponential(20)))
                    emit(step, t)
                else:
                    reached = reached and step != "created_workspace" and step != "completed_setup"
                    # integration is optional — failing it doesn't block the rest
                    if step in ("created_workspace", "completed_setup"):
                        reached = False

            # P1: teammate invite within first 7 days
            invited = rng.random() < CONFIG["invite_propensity"][role]
            if invited:
                emit("invited_teammate", u_signup + timedelta(days=float(rng.uniform(0.5, 7))))

            act_p = (CONFIG["activation_rate_with_invite"] if invited
                     else CONFIG["activation_rate_without_invite"])
            activated = rng.random() < act_p

            uses_automations = False
            if activated:
                activated_count += 1
                first_project = u_signup + timedelta(days=float(rng.uniform(1, 10)))
                emit("created_first_project", first_project)

                # P2: automations adoption among activated users
                uses_automations = rng.random() < CONFIG["automations_adoption_rate"]
                if uses_automations:
                    automations_adopter_on_account = True
                    emit("used_feature", first_project + timedelta(
                        days=float(rng.uniform(3, 30))), feature="automations")

                # Ongoing weekly usage until sim end (account churn trims later)
                wk, cur = 0, first_project
                weekly_rate = rng.uniform(3, 9)
                while cur < sim_end and wk < 60:
                    n_ev = rng.poisson(weekly_rate)
                    for _ in range(int(n_ev)):
                        name = str(rng.choice(CORE_EVENTS))
                        emit(name, cur + timedelta(days=float(rng.uniform(0, 7))))
                    if uses_automations and rng.random() < 0.7:
                        emit("used_feature", cur + timedelta(
                            days=float(rng.uniform(0, 7))), feature="automations")
                    cur += timedelta(days=7)
                    wk += 1
            else:
                # a couple of shallow events then dormancy
                for _ in range(int(rng.integers(0, 3))):
                    emit(str(rng.choice(CORE_EVENTS)),
                         u_signup + timedelta(days=float(rng.uniform(0, 10))))

            users.append({
                "user_id": user_id, "account_id": account_id, "role": role,
                "signup_date": u_signup.date().isoformat(),
                "_activated": activated, "_invited": invited,
            })
            account_users.append(user_id)

        # ------------------------------------------------------------------
        # Monthly account simulation: churn, expansion (P3), support tickets
        n_provisioned = len(account_users)
        activation_share = activated_count / max(n_provisioned, 1)
        churned = False
        churn_date = None
        cur_seats, cur_mrr = seats, mrr
        consecutive_high_util = 0
        price = seg["price_per_seat"]

        for m in month_starts(acc_signup, sim_end):
            if m < datetime(acc_signup.year, acc_signup.month, 1):
                continue
            if churned:
                break
            months_live = (m.year - acc_signup.year) * 12 + (m.month - acc_signup.month)
            if months_live < 1:
                continue

            # Churn hazard (P2 protective effect)
            hazard = (CONFIG["churn_hazard_with_automations"]
                      if automations_adopter_on_account
                      else CONFIG["monthly_churn_hazard_base"])
            if activation_share < 0.25:
                hazard *= CONFIG["churn_hazard_low_activation_multiplier"]
            if rng.random() < hazard:
                churned, churn_date = True, m + timedelta(days=float(rng.uniform(0, 27)))
                sub_events.append({
                    "subscription_event_id": _id("sub"), "account_id": account_id,
                    "event_type": "churn", "event_date": churn_date.date().isoformat(),
                    "mrr_delta": -cur_mrr, "mrr_after": 0,
                    "seats_after": 0, "plan": seg["plan"],
                })
                continue

            # P3: utilisation-driven expansion
            # seat utilisation = provisioned users actually logging in vs seats
            active_users = int(n_provisioned * rng.uniform(0.85, 1.0))

            # Make monthly activity observable in the event stream (so event-derived
            # MAU matches the latent utilisation driving expansion)
            month_active = rng.choice(account_users,
                                      size=min(active_users, len(account_users)),
                                      replace=False)
            for uid in month_active:
                events.append({
                    "event_id": _id("evt"), "user_id": str(uid),
                    "account_id": account_id, "event_name": "session_started",
                    "feature": "",
                    "event_ts": (m + timedelta(days=float(rng.uniform(0, 27))))
                                .isoformat(timespec="seconds"),
                })

            utilisation = active_users / max(cur_seats, 1)
            if utilisation > CONFIG["utilisation_threshold"]:
                consecutive_high_util += 1
            else:
                consecutive_high_util = 0

            expand_p = CONFIG["baseline_monthly_expansion_prob"]
            if consecutive_high_util >= 2:
                expand_p = CONFIG["expansion_prob_after_signal"]
            if rng.random() < expand_p:
                uplift = rng.uniform(*CONFIG["expansion_seat_uplift"])
                added = max(1, int(cur_seats * uplift))
                cur_seats += added
                delta = added * price
                cur_mrr += delta
                consecutive_high_util = 0
                sub_events.append({
                    "subscription_event_id": _id("sub"), "account_id": account_id,
                    "event_type": "expansion",
                    "event_date": (m + timedelta(days=float(rng.uniform(0, 27)))).date().isoformat(),
                    "mrr_delta": delta, "mrr_after": cur_mrr,
                    "seats_after": cur_seats, "plan": seg["plan"],
                })

            # Support tickets
            n_tickets = rng.poisson(CONFIG["monthly_ticket_rate"][seg_name])
            for _ in range(int(n_tickets)):
                sev = str(rng.choice(["low", "medium", "high"], p=[0.6, 0.3, 0.1]))
                tickets.append({
                    "ticket_id": _id("tkt"), "account_id": account_id,
                    "created_at": (m + timedelta(days=float(rng.uniform(0, 27)))).date().isoformat(),
                    "theme": str(rng.choice(TICKET_THEMES)),
                    "severity": sev,
                    "sentiment": str(rng.choice(["negative", "neutral", "positive"],
                                                p=[0.5, 0.4, 0.1] if sev == "high" else [0.2, 0.6, 0.2])),
                })

        # Trim events after churn
        if churned:
            cutoff = churn_date.isoformat(timespec="seconds") if isinstance(churn_date, datetime) else churn_date
            events[:] = [e for e in events
                         if e["account_id"] != account_id or e["event_ts"] <= cutoff]
        accounts[-1]["churned"] = churned
        accounts[-1]["churn_date"] = churn_date.date().isoformat() if churned else ""

    return accounts, users, events, sub_events, tickets


def write_csv(path, rows, drop_private=True):
    if not rows:
        return
    fields = [k for k in rows[0].keys() if not (drop_private and k.startswith("_"))]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"  wrote {path}  ({len(rows):,} rows)")


if __name__ == "__main__":
    out_dir = os.path.join(os.path.dirname(__file__), "..", "seeds")
    os.makedirs(out_dir, exist_ok=True)
    print("Generating Flywheel synthetic world...")
    accounts, users, events, sub_events, tickets = generate()
    write_csv(os.path.join(out_dir, "accounts.csv"), accounts)
    write_csv(os.path.join(out_dir, "users.csv"), users)
    write_csv(os.path.join(out_dir, "events.csv"), events)
    write_csv(os.path.join(out_dir, "subscription_events.csv"), sub_events)
    write_csv(os.path.join(out_dir, "support_tickets.csv"), tickets)
    print("Done.")
