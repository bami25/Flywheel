<p align="center">
  <img src="brand/flywheel_lockup.svg" alt="Flywheel" height="64">
</p>

# Flywheel — Growth Intelligence Prototype

AI-native growth operating system for B2B SaaS. This prototype proves the core
loop: **detect → diagnose → recommend → draft experiment → learn**, running on
a synthetic but realistic 12-month dataset for a fictional product ("Relay").

## Project structure

```
flywheel/
├── data_generator/
│   ├── generate_data.py     # builds the synthetic world (seeded, tweakable)
│   └── verify_patterns.py   # proves the planted insights are discoverable
├── seeds/                   # generated CSVs (git-ignore if large)
├── dbt/                     # dbt + DuckDB models  ← BUILD NEXT
└── app/                     # Streamlit front end  ← THEN THIS
```

## Quick start

```bash
pip install pandas numpy
cd data_generator
python3 generate_data.py     # writes CSVs to ../seeds/
python3 verify_patterns.py   # sanity-check the planted patterns
```

## The dataset

300 accounts, ~5,800 users, ~180k events across 12 months (Jul 2025–Jun 2026).
Five tables: `accounts`, `users`, `events`, `subscription_events`,
`support_tickets`.

Four growth insights are deliberately planted (the generator plants the
*causes*; the detection engine must find them from the data alone):

| # | Pattern | What the data shows |
|---|---------|---------------------|
| P1 | Activation cliff | Users inviting a teammate ≤7 days activate at ~62% vs ~11% |
| P2 | Hidden sticky feature | ~16% of activated users adopt `automations`, but adopter accounts churn 7% vs 23% and expand 2.3x |
| P3 | Expansion signal | Seat utilisation >80% for 2 consecutive months precedes expansion |
| P4 | Onboarding drop | `connected_integration` step converts at ~32% |

## Key definitions

- **Activated user** — fired `created_first_project` within 14 days of signup.
- **Seat utilisation** — monthly active users ÷ seats purchased.
- **Expansion-qualified account** — utilisation > 0.8 for 2 consecutive months.

## Build roadmap

1. **dbt models** (DuckDB): `stg_*` staging models per CSV, then marts:
   `dim_users` (activation flags, invite flags), `dim_accounts` (churn,
   automations adoption, activation share), `fct_onboarding_funnel`,
   `fct_monthly_account_health` (MAU, utilisation, MRR).
2. **Detection engine** (Python): rules scan the marts for funnel drop-offs,
   feature/retention correlations, and utilisation signals → structured
   findings (metric evidence, cohort, magnitude).
3. **Recommendation layer** (LLM): each finding → diagnosis, ranked
   recommendation (impact / confidence / effort), and a full experiment brief
   (hypothesis, cohort, primary + guardrail metrics, channel).
4. **Streamlit app**: opportunity feed → evidence drill-down → approve/dismiss
   → experiment log (the learning-memory v0).

## Design principle

The demo insights are planted so the demo always lands — but the detection
logic is real. Swap the seeds for real data and the same pipeline runs.