"""The Finding contract (detection_spec.md section 1). Detection rules and
the ranking/LLM/persistence layers all speak this schema — no inventing
fields elsewhere."""
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
import hashlib
import json


@dataclass
class Finding:
    finding_type: str          # "funnel_dropoff" | "activation_gap" | "sticky_feature" | "expansion_signal"
    title: str
    metric_evidence: dict
    affected_cohort: dict
    magnitude: float
    sample_size: int
    source_models: list[str]
    caveats: list[str] = field(default_factory=list)
    detected_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    finding_id: str = field(init=False, default="")

    def __post_init__(self):
        # deterministic on (finding_type, cohort) only, so re-runs dedupe
        # regardless of detected_at
        cohort_key = json.dumps(self.affected_cohort, sort_keys=True, default=str)
        digest_input = f"{self.finding_type}:{cohort_key}"
        self.finding_id = hashlib.sha256(digest_input.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str, indent=2)
