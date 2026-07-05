# Flywheel — Detection & Recommendation Engine Spec

This is the build spec for the next layer. Implementation target:
`engine/` directory. Pure-Python detection (no LLM) + one LLM call per
finding for diagnosis/recommendation. All queries run against the dbt
marts in `flywheel.duckdb`.

---

## 1. The Finding schema (the contract)

Every detection rule emits zero or more `Finding` objects. This schema is
consumed by the LLM layer and the Streamlit UI — do not let either layer
invent fields outside it.

```python
@dataclass
class Finding:
    finding_id: str            # deterministic hash of (finding_type + cohort), so re-runs dedupe
    finding_type: str          # "funnel_dropoff" | "activation_gap" | "sticky_feature" | "expansion_signal"
    title: str                 # short human label, e.g. "Activation cliff: teammate invites"
    metric_evidence: dict      # the raw numbers, e.g. {"activation_with_invite": 0.624, "activation_without": 0.109}
    affected_cohort: dict      # machine-readable cohort def, e.g. {"filter": "invited_within_7d = false", "n": 4743}
    magnitude: float           # normalised 0-1 effect size (rule-specific, documented below)
    sample_size: int           # smallest n backing the claim — LLM must caveat if < 100
    detected_at: str           # ISO timestamp
    source_models: list[str]   # dbt models the evidence came from, e.g. ["dim_users"]
    caveats: list[str]         # rule-authored caveats (e.g. correlational evidence) —
                                # the LLM layer must reflect these in the diagnosis
                                # and shape the recommendation accordingly
```

## 2. Detection rules (pure SQL/Python, no LLM)

### R1 — funnel_dropoff
Scan `fct_onboarding_funnel`. Flag any step where step-conversion < 50%
AND entering users >= 200.
- magnitude = 1 - conversion_rate
- Expected to fire on: `connected_integration` (~32%).

### R2 — activation_gap
From `dim_users`, compare activation rate across boolean behavioural
flags (start with `invited_within_7d`; design so new flags are one line
to add). Flag when gap > 20 percentage points and both cohorts n >= 100.
- magnitude = abs(rate_a - rate_b)
- Expected to fire on: invite cliff (~62% vs ~11%).

### R3 — sticky_feature
From `dim_accounts`: for each feature-adoption flag (start:
`has_automations_adopter`), compare churn rate and expansion rate between
adopter and non-adopter accounts. Flag when churn differs by > 8pp or
expansion ratio > 1.5x, with >= 30 accounts per side.
- magnitude = max(churn_gap, expansion_rate_gap) — both as raw 0-1
  proportion differences (see section 3 on why no rule gets a private
  normalisation constant)
- caveats = ["correlational — adoption may reflect account health rather
  than cause it"] — always attached; this rule's evidence can't
  distinguish "automations causes retention" from "healthy accounts adopt
  automations"
- Expected to fire on: automations (~5% vs ~29% churn in one run; exact
  split varies by draw).

### R4 — expansion_signal
From `fct_monthly_account_health`: accounts with utilisation > 0.8 for
the 2 most recent consecutive months AND no expansion event in the last
60 days. These are *individual account opportunities* — emit one finding
listing the qualifying accounts (cohort n = count).
- magnitude = mean utilisation of qualifying accounts

## 3. Ranking

Score each finding before the LLM sees it:

```
priority = magnitude * log10(sample_size) * type_weight
type_weight: activation_gap 1.0, funnel_dropoff 0.7, sticky_feature 0.9, expansion_signal 0.8
```

**Magnitudes must be commensurable across rules.** Every rule's magnitude
is a raw 0-1 outcome-gap or proportion — no rule gets a private
normalisation constant (e.g. dividing by an arbitrary reference scale).
A magnitude of 0.48 must mean the same thing — a 48-point gap on some
outcome — regardless of which rule produced it. This was violated once
(R3 divided its churn gap by an arbitrary 0.25) and produced a ranking
that inverted the actual evidence size; don't reintroduce it when adding
new rules.

- R1: `1 - conversion_rate` (raw)
- R2: `abs(rate_a - rate_b)` (raw)
- R3: `max(churn_gap, expansion_rate_gap)` (raw, see R3 above)
- R4: mean utilisation of qualifying accounts (raw)

`type_weight` is the one place rule-type judgment is allowed to enter —
it encodes how directly a finding type is tied to a proven outcome
(activation/revenue) versus unproven friction (funnel_dropoff) or
correlational evidence (sticky_feature), not the size of the effect.

Deterministic ranking from evidence — the LLM refines *confidence and
effort*, it does not decide priority order alone. Every score must be
reproducible by hand from the finding's own `magnitude`, `sample_size`,
and `finding_type` fields.

## 4. LLM layer (one call per finding)

Input: the Finding JSON only. Never raw tables. System prompt must
instruct: respond ONLY with JSON matching this schema, ground every claim
in metric_evidence, and flag low confidence when sample_size < 100.

```json
{
  "diagnosis": "1-3 sentences: likely cause, why it matters",
  "recommendation": "the single next action",
  "scores": {"impact": 1-5, "confidence": 1-5, "effort": 1-5},
  "experiment_brief": {
    "hypothesis": "If we X for cohort Y, metric Z will improve by ~N%",
    "cohort_definition": "copy affected_cohort.filter, refine in words",
    "primary_metric": "...",
    "guardrail_metric": "...",
    "channel": "in-app | email | sales-touch | product-change",
    "duration_weeks": 2-6,
    "owner_role": "growth PM | lifecycle | product | sales"
  }
}
```

Parse defensively (strip code fences, try/except JSON). On parse failure,
retry once, then store the finding with `recommendation_status: "failed"`.

## 5. Persistence (memory layer v0)

Two DuckDB tables the Streamlit app reads/writes:

- `findings` — every Finding + its LLM output JSON + priority score.
- `experiments` — created when a user approves a brief:
  (experiment_id, finding_id, status: proposed/approved/running/completed,
  approved_at, outcome_notes, observed_lift). Seed 2-3 completed rows for
  demo credibility.

## 6. Acceptance test

`python engine/run_detection.py` must satisfy these draw-independent
invariants (not a specific rank order, which depends on the random draw
and will legitimately shift run to run):

1. All four planted patterns fire as findings.
2. Each finding's metric_evidence matches ground truth computed directly
   from the CSVs (e.g. `verify_patterns.py`-style aggregation) to within
   0.5pp.
3. Ranking is deterministic, and every `priority` score is reproducible
   by hand from the finding's own `magnitude`, `sample_size`, and
   `finding_type` — this determinism/explainability, not any fixed rank
   order, is the actual demo claim.

Note: activation_gap and funnel_dropoff can legitimately be a near-tie
(both are real, similarly-sized levers) — a future draw may flip their
order without indicating a bug.

## 7. File layout

```
engine/
├── schema.py          # Finding dataclass + JSON serialisation
├── rules.py           # R1-R4, each: (duckdb_conn) -> list[Finding]
├── ranking.py         # priority scoring
├── recommend.py       # LLM call, prompt template, defensive parsing
├── persist.py         # findings/experiments table read/write
└── run_detection.py   # CLI entrypoint: detect -> rank -> recommend -> persist
```
