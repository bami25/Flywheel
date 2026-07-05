"""LLM recommendation layer (detection_spec.md section 4). One call per
finding -> diagnosis, recommendation, scores, experiment brief. Structured
outputs guarantee schema-valid JSON; a numeric-grounding check on top of
that guards against the model inventing a lift/percentage that isn't in
metric_evidence -- the failure mode that matters most here."""
import json
import os
import re

import anthropic

from schema import Finding

DEFAULT_MODEL = os.environ.get("FLYWHEEL_LLM_MODEL", "claude-haiku-4-5")

SYSTEM_PROMPT = """You are the recommendation layer for Flywheel, a B2B SaaS growth intelligence tool.

You will receive one Finding as JSON: a detection rule's output with metric_evidence
(the raw numbers), affected_cohort, magnitude, sample_size, and caveats.

Respond with JSON matching the given schema.

Rules:
- Every quantitative claim (percentages, counts, deltas) must come from metric_evidence.
  Never invent a number that isn't in metric_evidence or directly derivable from it
  (e.g. a percentage form of a fraction that's already there).
- If sample_size < 100, say so explicitly in the diagnosis and lower "confidence".
- If the finding has any "caveats", reflect them in the diagnosis (e.g. correlational
  evidence) and shape the recommendation accordingly -- for correlational evidence,
  the right recommendation is often a causality test, not a rollout.
- State the hypothesis in the standard form: "If we X for cohort Y, we expect metric
  Z to improve because ...".
- Write every field in plain English for a human reader -- never a database
  column name, snake_case identifier, or code-style token (e.g. write
  "activation rate within 14 days of signup", not "activation_rate"; write
  "time to first core action", not "signup_to_first_value_time"). This
  applies to primary_metric and guardrail_metric especially.
- Write in the neutral, precise voice of an experienced growth PM writing an
  experiment brief for their team. No marketing language, no hedging filler,
  no exclamation points."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "diagnosis": {"type": "string"},
        "recommendation": {"type": "string"},
        "scores": {
            "type": "object",
            "properties": {
                "impact": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
                "confidence": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
                "effort": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
            },
            "required": ["impact", "confidence", "effort"],
            "additionalProperties": False,
        },
        "experiment_brief": {
            "type": "object",
            "properties": {
                "hypothesis": {"type": "string"},
                "cohort_definition": {"type": "string"},
                "primary_metric": {"type": "string"},
                "guardrail_metric": {"type": "string"},
                "channel": {
                    "type": "string",
                    "enum": ["in-app", "email", "sales-touch", "product-change"],
                },
                "duration_weeks": {"type": "integer", "enum": [2, 3, 4, 5, 6]},
                "owner_role": {"type": "string"},
            },
            "required": [
                "hypothesis", "cohort_definition", "primary_metric",
                "guardrail_metric", "channel", "duration_weeks", "owner_role",
            ],
            "additionalProperties": False,
        },
    },
    "required": ["diagnosis", "recommendation", "scores", "experiment_brief"],
    "additionalProperties": False,
}

_GROUNDING_FIELDS = ["diagnosis", "recommendation"]
_BRIEF_GROUNDING_FIELDS = ["hypothesis", "cohort_definition", "primary_metric", "guardrail_metric"]

# structural window/cadence constants, not detection evidence -- these show up
# in free-text descriptions ("within 14 days", "30-day churn") as reasonable
# experiment-design choices, not fabricated stats
_SAFE_CONSTANTS = {7.0, 14.0, 21.0, 28.0, 30.0, 45.0, 60.0, 90.0, 100.0}

# require non-alphanumeric context so digits embedded in identifiers (e.g. the
# "588" in "acc_2b7cc1f588") never get extracted as a claimed number
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d[\d,]*\.?\d*(?![A-Za-z0-9_])")
_LIST_MARKER_RE = re.compile(r"\(\d+\)")  # "(1)", "(2)" enumeration markers


def _numbers_in(text: str) -> list[float]:
    text = _LIST_MARKER_RE.sub("", text)
    out = []
    for m in _NUMBER_RE.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            continue
    return out


def _grounded_numbers(finding: Finding) -> set[float]:
    grounded = set()

    def add(v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return
        for candidate in (f, round(f, 1), round(f), round(f * 100, 1), round(f * 100)):
            grounded.add(candidate)

    add(finding.magnitude)
    add(finding.sample_size)
    for v in finding.metric_evidence.values():
        if isinstance(v, (int, float)):
            add(v)
    for k, v in finding.affected_cohort.items():
        if k == "account_ids":
            continue
        if isinstance(v, (int, float)):
            add(v)
        elif isinstance(v, str):
            # thresholds embedded in the cohort filter description itself
            # (e.g. "utilisation > 0.8 for 2 most recent consecutive months")
            for x in _numbers_in(v):
                add(x)
    return grounded


def _is_grounded(x: float, grounded: set[float]) -> bool:
    if round(x, 1) in _SAFE_CONSTANTS:
        return True
    return any(abs(x - g) < 0.6 for g in grounded)


def check_numeric_grounding(parsed: dict, finding: Finding) -> list[float]:
    """Every number in the free-text fields must trace back to metric_evidence.
    Returns the numbers that don't -- the anti-hallucination guard."""
    grounded = _grounded_numbers(finding)
    ungrounded = []
    texts = [parsed.get(f, "") for f in _GROUNDING_FIELDS]
    brief = parsed.get("experiment_brief", {})
    texts += [brief.get(f, "") for f in _BRIEF_GROUNDING_FIELDS]
    for text in texts:
        for x in _numbers_in(text):
            if not _is_grounded(x, grounded):
                ungrounded.append(x)
    return ungrounded


def _call(client: anthropic.Anthropic, finding: Finding, model: str) -> dict:
    # this is a short structured-output completion, not a reasoning task --
    # disable thinking on models where it's on by default (Sonnet 5+, Opus
    # 4.6+) so the token budget goes to the JSON output, not reasoning.
    # Haiku 4.5 doesn't support the thinking param at all -- omit it there.
    extra = {} if "haiku" in model else {"thinking": {"type": "disabled"}}
    response = client.messages.create(
        model=model,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        output_config={"format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}},
        messages=[{"role": "user", "content": finding.to_json()}],
        **extra,
    )
    if response.stop_reason == "refusal":
        raise ValueError("model refused")
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


def recommend(finding: Finding, model: str = DEFAULT_MODEL) -> dict:
    """One call per finding (with one retry on parse failure). Returns
    {"status": "ok"|"failed", "output": dict|None, "ungrounded_numbers": [...]}."""
    client = anthropic.Anthropic()
    last_error = None
    for _ in range(2):
        try:
            parsed = _call(client, finding, model)
            return {
                "status": "ok",
                "output": parsed,
                "ungrounded_numbers": check_numeric_grounding(parsed, finding),
            }
        except (json.JSONDecodeError, StopIteration, ValueError, KeyError) as e:
            last_error = e
            continue
    return {"status": "failed", "output": None, "ungrounded_numbers": [], "error": str(last_error)}
