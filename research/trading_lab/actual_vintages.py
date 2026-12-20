"""Research-only resolution of outcome versions from verified availability evidence.

No storage, trading, or verification of the supplied evidence is performed here.
The caller must validate the exact object/hash and proof independently.
"""
from dataclasses import dataclass, replace
from datetime import datetime
from .forecast_contract import Forecast, Actual, score, _aware

@dataclass(frozen=True)
class VerifiedActual:
    actual: Actual
    evidence_id: str
    verified_at: datetime
    revision_published_at: datetime | None = None

    def __post_init__(self):
        _aware(self.verified_at)
        if not self.evidence_id or self.verified_at < self.actual.available_at:
            raise ValueError("Invalid availability evidence chronology or identity")
        if self.revision_published_at is not None:
            _aware(self.revision_published_at)
            if not self.actual.target_end_at <= self.revision_published_at <= self.verified_at:
                raise ValueError("Invalid publication chronology")

def resolve(forecast: Forecast, versions, as_of: datetime, policy="first_verified"):
    """Return a score for one exact target, at one cutoff, without rewriting older scores.

    First policy freezes the earliest proved version; latest policy is a separate
    correction series ordered by proof receipt, not publication. The additional
    as_of_latest_published policy requires caller-authenticated publication times.
    Ties between distinct versions are ambiguous, not ordered
    by arbitrary version strings. Evidence dated after the cutoff is ignored.
    """
    _aware(as_of)
    if as_of < forecast.issued_at or policy not in ("first_verified","as_of_latest","as_of_latest_published"):
        raise ValueError("Invalid cutoff or policy")
    expected = (forecast.asset_id,forecast.target_id,forecast.target_start_at,forecast.target_end_at)
    seen = {}
    for item in versions:
        a = item.actual
        if (a.asset_id,a.target_id,a.target_start_at,a.target_end_at) != expected:
            raise ValueError("Outcome does not match forecast target")
        if item.verified_at > as_of:
            continue
        previous = seen.get(a.version)
        if previous is not None:
            if previous.actual != a or previous.revision_published_at != item.revision_published_at:
                raise ValueError("Conflicting outcome version")
            # More than one proof for the same immutable version: use earliest.
            if (item.verified_at,item.evidence_id) >= (previous.verified_at,previous.evidence_id):
                continue
        seen[a.version] = item
    base = {"policy":policy,"forecast_id":forecast.forecast_id,"as_of":as_of.isoformat(),
            "model_version":forecast.model_version,"input_snapshot_id":forecast.input_snapshot_id,
            "target_id":forecast.target_id,"target_start_at":forecast.target_start_at.isoformat(),
            "target_end_at":forecast.target_end_at.isoformat(),"eligible_versions":len(seen)}
    if not seen:
        return {**base,**score(forecast,None,as_of),"evidence_id":None}
    if policy == "as_of_latest_published" and any(v.revision_published_at is None for v in seen.values()):
        return {**base,"status":"publication_unknown","evidence_id":None,"resolved_at":None}
    chooser = min if policy=="first_verified" else max
    def order(v):
        return v.revision_published_at if policy=="as_of_latest_published" else v.verified_at
    when = chooser(order(v) for v in seen.values())
    candidates = [v for v in seen.values() if order(v)==when]
    if len(candidates)!=1:
        return {**base,"status":"ambiguous","evidence_id":None,"resolved_at":None}
    chosen = candidates[0]
    # Score availability is based on proved read, not claimed publication time.
    proven = replace(chosen.actual,available_at=chosen.verified_at)
    return {**base,**score(forecast,proven,as_of),"evidence_id":chosen.evidence_id,
            "claimed_available_at":chosen.actual.available_at.isoformat(),
            "revision_published_at":chosen.revision_published_at.isoformat() if chosen.revision_published_at else None}
