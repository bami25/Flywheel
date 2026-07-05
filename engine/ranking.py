"""Priority ranking (detection_spec.md section 3). Deterministic from
evidence -- the LLM layer refines confidence/effort, not priority order."""
import math

from schema import Finding

TYPE_WEIGHT = {
    "activation_gap": 1.0,
    # funnel drop-offs measure friction, not proven outcome linkage; gaps
    # tied directly to activation/revenue outcomes rank higher. v2: compute
    # outcome linkage empirically per step instead of a static weight.
    "funnel_dropoff": 0.7,
    "sticky_feature": 0.9,
    "expansion_signal": 0.8,
}


def priority(finding: Finding) -> float:
    weight = TYPE_WEIGHT[finding.finding_type]
    return finding.magnitude * math.log10(max(finding.sample_size, 1)) * weight


def rank(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=priority, reverse=True)
